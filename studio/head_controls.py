"""Material correspondence and grouped edits for the independent -Y portrait layers.
Only operates on validated passive function surfaces, never evaluates source code.
"""

import copy
import numpy as np

from morpheion_core.core import check
from morpheion_core.function_mesh import load
from morpheion_core.head_profile import blank_lift, compact_face
from morpheion_core.projection import intersections, bounds
from morpheion_core.routes import number
from morpheion_core.sculpt import FEATURE_GROUPS, disabled_layers

# Eye width, spacing and tilt historically move the brow as well. Eye
# elevation and visibility address the eye itself, independently of the brow.
EYE = FEATURE_GROUPS["eyes"] | FEATURE_GROUPS["brows"]
LIP = FEATURE_GROUPS["mouth"]
NOSE = FEATURE_GROUPS["nose"]
LIMITS = {"眼距": 6, "眼宽": 6, "眼尾": 3, "口宽": 8, "嘴角": 2, "鼻宽": 4,
          "眼位高度": 4, "鼻位高度": 4}
POSITIONS = {"眼位高度": "eye_height", "鼻位高度": "nose_position"}


def set_groups(pen, groups):
    """Toggle the contribution of a whole feature without rewriting its saved gains."""
    check(type(groups) is dict and groups.keys() <= FEATURE_GROUPS.keys()
          and all(type(enabled) is bool for enabled in groups.values()),
          "五官开关仅支持 eyes、brows、nose、mouth 的布尔值")
    check(type(pen) is dict and type(pen.get("雕刻")) is list, "五官开关需要头面雕刻层")
    disabled_layers(pen)
    before = set(pen.get("disabled_features", []))
    after = before.difference(groups) | {name for name, enabled in groups.items() if not enabled}
    required = set().union(*(FEATURE_GROUPS[g] for g in groups))
    labels = {layer["名称"] for layer in pen["雕刻"]}
    check(required <= labels, "五官开关缺少对应层 " + "、".join(sorted(required - labels)))
    check(before == after or "护片" not in pen, "切换五官前请先撤回护片")
    if after:
        disabled_layers(dict(pen, disabled_features=sorted(after)))
        pen["disabled_features"] = sorted(after)
    else:
        pen.pop("disabled_features", None)
    return sorted(after)


def blank_offsets(shape):
    """Translate facial groups as a whole to preserve local lip and eyelid profiles."""
    source = shape.get("函数面", {})
    check(isinstance(source, dict) and isinstance(source.get("参数", {}), dict), "头面需要有效的函数参数")
    params = source.get("参数", {})
    if "head_basis" not in params or params.get("粗模") != 1 or params.get("肖像") != 1:
        return {}
    # A passive recipe can come from another generator. Validate the
    # displacement inputs before they can size the chin inspection grid.
    scale = number(params.get("face_height_scale", 1), .68, 1.1, "face_height_scale")
    middle = number(params.get("midface_height", 0), -7, 7, "midface_height")
    lower = number(params.get("lower_face_height", 0), -10, 10, "lower_face_height")
    if (scale, middle, lower) == (1, 0, 0):
        return {}

    def dz(z):
        return round(float(blank_lift(z, params)), 7)

    return {
        **dict.fromkeys(EYE - {"眉弓"}, dz(151)), "眉弓": dz(164),
        **dict.fromkeys(LIP, dz(94)),
        "鼻尖": dz(116), "鼻翼": dz(116), "鼻梁": dz(131),
        "下巴": dz(69), "颧颊": dz(126), "下颊两侧": dz(96),
    }


def place_head(shape, pen):
    """Locate a fresh built-in portrait layer once. Stored strokes already use world mm."""
    offset = blank_offsets(shape)
    if not offset:
        return
    for name, _, point, _ in contacts(pen):
        if offset.get(name):
            point[1] = round(point[1] + offset[name], 7)
    params = shape["函数面"]["参数"]
    compact = compact_face(params)
    for layer in pen["雕刻"]:
        if compact and params["head_basis"] == 1 and layer["名称"] == "下巴":
            # Reduce the tip stamp as the free underside gets closer. Keep
            # the separate support under the lower lip and user gains intact.
            for brush in layer["笔"]:
                if brush.get("中心") == layer["落点"]:
                    brush["深度"] *= (params["face_height_scale"] / .9)**3
        if compact and layer["名称"] in {"颧颊", "鼻梁"}:
            # A compact face leaves the front neck visible under the chin.
            # Keep the long brush tails on the facial sheet.
            layer["深度窗"] = [36, 130, 16]
        if "纵窗" in layer and offset.get(layer["名称"]):
            layer["纵窗"] = [round(z + offset[layer["名称"]], 7) for z in layer["纵窗"]]


def inspection_offsets(shape, profile):
    """Combine the blank's fixed datum with subsequent sculpt deltas, without moving the mesh."""
    from morpheion_core.head_profile import lift, shifts, station

    blank = blank_offsets(shape)
    params = shape["函数面"]["参数"] if blank else None
    offset = shifts(profile, params)
    offset["下颊两侧"] = float(lift(station(96, params), profile, params))
    for name, dz in blank.items():
        offset[name] = offset.get(name, 0.) + dz
    offset["上睑沟"] = offset.get("上睑", 0.)
    offset["下睑沟"] = offset.get("下睑", 0.)
    offset["颏尖体量"] = offset["下巴"]
    offset["颏唇交界"] = (offset["下巴"] + offset["下唇"]) / 2
    return offset


def contacts(pen, split=False):
    """Mutable 2D coordinates, in the layer's own frame. Path pressures stay intact."""
    for layer in pen["雕刻"]:
        check(layer["视向"] == "-Y", "头面联动仅支持正面雕刻，双耳由立耳单独处理")
        check(
            not any("平移" in b for b in layer["笔"] + layer.get("对侧", {}).get("笔", [])),
            "含平移的自定义笔请单独重设落点",
        )
        if split and layer.get("镜像") and "对侧" not in layer:
            layer["对侧"] = copy.deepcopy({k: layer[k] for k in ("笔", "落点")})
        for sign, local in [(1, layer)] + ([(-1, layer["对侧"])] if "对侧" in layer else []):
            yield layer["名称"], sign, local["落点"], None
            for stroke in local["笔"]:
                if "中心" in stroke:
                    yield layer["名称"], sign, stroke["中心"], stroke
                else:
                    for point in stroke["线"]:
                        yield layer["名称"], sign, point, stroke


def stamp(stroke, jac):
    """Push forward the two ellipse axes, retaining shear by refitting the principal axes."""
    if np.max(abs(jac - np.eye(2))) < 1e-9:
        return
    t = np.deg2rad(stroke.get("转角", 0))
    c, s = np.cos(t), np.sin(t)
    axes = np.array([[c, s], [-s, c]]) * np.asarray(stroke["半径"])[:, None]
    _, r, v = np.linalg.svd(axes @ jac)
    angle = np.rad2deg(np.arctan2(v[0, 1], v[0, 0]))
    stroke["半径"] = r.round(7).tolist()
    stroke["转角"] = round(float((angle + 90) % 180 - 90), 7)


def write_points(refs, xy, jac):
    """Map elliptic stamps, control points and mean transverse line width."""
    paths = {}
    for (name, sign, point, stroke), coord, matrix in zip(refs, xy, jac):
        if stroke is not None:
            if "线" in stroke:
                paths.setdefault(id(stroke), (stroke, [], []))[1].append(point[:2])
                paths[id(stroke)][2].append(matrix)
            else:
                stamp(stroke, matrix)
        point[:2] = coord.round(7).tolist()
    for stroke, points, matrices in paths.values():
        tangent = np.diff(points, axis=0)
        J = (np.array(matrices[1:]) + matrices[:-1]) * 0.5
        length = np.linalg.norm(tangent, axis=1)
        projected = np.linalg.norm(np.einsum("ij,ijk->ik", tangent, J), axis=1)
        scale = np.average(np.linalg.det(J) * length / projected, weights=length)
        stroke["半径"] = round(float(stroke["半径"] * scale), 7)


def inverse(mesh, xy):
    """Projected front points to (u,v) and local differentials in material coordinates."""
    p = mesh["v"]
    u, v = mesh["函数网格"]["格数"]
    ids = np.zeros((len(xy), 3), int)
    weights = np.zeros_like(ids, float)

    def hits():
        box = bounds(p, mesh["f"])
        bands = np.floor(xy[:, 1] / 6)
        for band in np.unique(bands):
            idx = np.flatnonzero(bands == band)
            for i, z, tri, w in intersections(p, mesh["f"], "-Y", xy[idx], box):
                yield idx[i], z, tri, w

    for i, z, tri, w in hits():
        k = z.argmax()
        check(z[k] > 25, "目标在面前区以外")
        ids[i], weights[i] = tri[k], w[k]
    check(np.all(weights.sum(1) > 0.99), "换坯有落点在轮廓以外")
    grid = np.stack(((ids % u) / u, (ids // u + 1) / v), axis=2)
    check(
        np.all((grid[:, :, 0] > 0.25) & (grid[:, :, 0] < 0.75)) and np.max(grid[:, :, 1]) < 1,
        "换坯不能跨缝或跨极点",
    )
    t = p[ids]
    front = t[:, :, [0, 2]]
    jac = np.linalg.solve(front[:, 1:] - front[:, :1], grid[:, 1:] - grid[:, :1])
    return np.einsum("ij,ijk->ik", weights, grid), np.einsum("ij,ijk->ik", weights, t), jac


def sample(mesh, uv):
    """Same a-c diagonal as function_mesh.lattice, with the two pole vertices excluded."""
    u, v = mesh["函数网格"]["格数"]
    q = uv * [u, v] - [0, 1]
    i, j = np.floor(q).astype(int).T
    check(np.all((i >= 0) & (i < u - 1) & (j >= 0) & (j < v - 2)), "目标格越界")
    a, b = (q - np.floor(q)).T
    x = i + j * u
    tri = np.column_stack([x, x + np.where(a >= b, 1, u), x + u + 1])
    w = np.stack([1 - np.maximum(a, b), abs(a - b), np.minimum(a, b)], axis=1)
    t = mesh["v"][tri]
    grid = np.stack(((tri % u) / u, (tri // u + 1) / v), axis=2)
    front = t[:, :, [0, 2]]
    jac = np.linalg.solve(grid[:, 1:] - grid[:, :1], front[:, 1:] - front[:, :1])
    return np.einsum("ij,ijk->ik", w, t), jac


def common_grid(a, b):
    """Match the same C++ samples at both densities to avoid fitting tessellation noise."""
    if len(a["v"]) == len(b["v"]):
        return a, b
    lo, hi = sorted([a, b], key=lambda m: len(m["v"]))
    u, v = hi["函数网格"]["格数"]
    # The two poles follow the interior rows. First common row has V=2/v.
    grid = hi["v"][:-2].reshape(v - 1, u, 3)[1::2, ::2]
    subset = dict(lo, v=np.vstack([grid.reshape(-1, 3), hi["v"][-2:]]))
    return (lo, subset) if a is lo else (subset, lo)


def refine_paths(pen, src, dst):
    """Fit each segment to the non-affine map. Mandatory input knots preserve pressure."""
    paths = {}
    for _, side, _, stroke in contacts(pen, True):
        if stroke is not None and "线" in stroke:
            paths[id(stroke)] = (side, stroke)
    blocks = []
    probes = []
    for side, stroke in paths.values():
        path = np.array(stroke["线"])
        for a, b in zip(path, path[1:]):
            steps = max(4, int(np.ceil(np.linalg.norm((a - b)[:2]) / 0.22)))
            check(steps <= 256 and len(probes) + steps < 16384, "换坯路径过长，请拆分后重试")
            q = np.linspace(a, b, steps + 1)
            blocks.append((stroke, q))
            probes.extend(q[:, :2] * [side, 1])
        stroke["线"] = [path[0].tolist()]
    if not probes:
        return 0
    uv, _, _ = inverse(src, np.array(probes))
    mapped = sample(dst, uv)[0][:, [0, 2]]
    pos = added = 0

    def append(q, p, path):
        if len(q) > 2:
            deviation = np.linalg.norm(p - np.linspace(p[0], p[-1], len(p)), axis=1)
            k = deviation.argmax()
            if deviation[k] > 0.018:
                append(q[: k + 1], p[: k + 1], path)
                append(q[k:], p[k:], path)
                return
        path.append(q[-1].tolist())

    for stroke, q in blocks:
        path = stroke["线"]
        count = len(path)
        append(q, mapped[pos : pos + len(q)], path)
        check(len(path) <= 48, "补点后超过单笔 48 节点，请拆笔")
        added += len(path) - count - 1
        pos += len(q)
    return added


def transfer_windows(pen, old, new):
    """Move only recognised built-in windows across compact and regular blanks."""
    from pathlib import Path
    from morpheion_core import json_io

    if not any(compact_face(form["参数"]) for form in (old, new)):
        return
    template = Path(__file__).resolve().parent / "samples" / "head-detail.json"

    def defaults(form):
        built = json_io.loads(template.read_bytes())
        place_head({"函数面": form}, built)
        return {layer["名称"]: layer for layer in built["雕刻"]}

    before, after = defaults(old), defaults(new)
    for layer in pen["雕刻"]:
        name = layer["名称"]
        if name not in {"颧颊", "鼻梁"}:
            continue
        for key in ("纵窗", "深度窗"):
            if layer.get(key) != before[name].get(key):
                continue
            if key in after[name]:
                layer[key] = after[name][key]
            else:
                layer.pop(key, None)


def transfer(shape, new, verbose=False):
    """Move each side independently. Preserve depth *relative to* the underlying blank."""
    old = shape["函数面"]
    check(set(new) == {"函数面"}, "换坯目标要用未雕刻的独立函数粗模")
    target = new["函数面"]
    check(old["参数"].get("head_basis") == target["参数"].get("head_basis"),
          "换坯不能跨 head_basis，材料坐标不同，请在新头坯上重新落笔")
    check(old["源摘要"] == target["源摘要"], "换坯限定同源码，坐标系变化须重设落点")
    for form in (old, target):
        params = form["参数"]
        check(
            form["类型"] == "球面"
            and form["格数"] in ([144, 112], [288, 224])
            and params.get("粗模") == params.get("肖像") == 1
            and not params.get("试验"),
            "换坯只支持同型肖像粗模",
        )
    edits = shape.get("修形", [])
    check(
        isinstance(edits, list) and len(edits) == 1 and "雕刻" in edits[0],
        "换坯需要单组头面雕刻，不能跳过其他修形",
    )
    pen = edits[0]
    # Rigid eye and nose translations are already in the material strokes.
    # No base deformation needs undoing or replaying when only these are set.
    check(set(pen.get("head_proportions", {})) <= set(POSITIONS.values()),
          "先换坯，再改头面比例，以免重复迁移落点")
    src, dst = load(old)[0], load(target)[0]
    added = refine_paths(pen, src, dst)
    refs = list(contacts(pen))
    sign = np.array([[side, 1] for _, side, _, _ in refs])
    xy = np.array([pt[:2] for _, _, pt, _ in refs]) * sign
    lines = np.array(
        [
            i
            for i, (_, _, _, obj) in enumerate(refs[:-1])
            if obj is not None and "线" in obj and refs[i + 1][3] is obj
        ],
        int,
    )

    def samples(q, fractions):
        return np.vstack([q] + [q[lines] * (1 - t) + q[lines + 1] * t for t in fractions])

    n = len(refs)
    src_uv, _, inverse_jac = inverse(src, xy)
    predicted, forward_jac = sample(dst, src_uv)
    jac = inverse_jac @ forward_jac
    check(
        np.min(np.linalg.det(jac)) > 0.35 and np.linalg.svd(jac, compute_uv=False).max() < 2,
        "投影折返或跨越轮廓，请重设落点",
    )
    write_points(refs, predicted[:, [0, 2]] * sign, sign[:, :, None] * jac * sign[:, None, :])
    # Four interior probes per resulting segment, independent of the fit.
    tests = [0.17, 0.37, 0.63, 0.83]
    probes = samples(xy, tests)
    src_uv, p, _ = inverse(src, probes)
    predicted = sample(dst, src_uv)[0]
    placed = samples(np.array([pt[:2] for _, _, pt, _ in refs]) * sign, tests)
    back_uv, observed, _ = inverse(dst, placed)
    error = np.linalg.norm(sample(src, back_uv)[0] - p, axis=1)
    check(error[:n].max() < 1e-4, "落点被遮挡或回投不一致")
    fixed = np.linalg.norm(predicted[:, [0, 2]] - probes, axis=1)
    projected = np.linalg.norm(predicted[:, [0, 2]] - placed, axis=1)
    check(max(error.max(), projected.max()) < 0.05, "换坯线笔中段偏差超过 0.05 mm，请检查比例")
    density = {}
    if old["格数"] != target["格数"]:
        a, b = common_grid(src, dst)
        shared = sample(b, inverse(a, probes)[0])[0]
        density["离散影响mm"] = round(
            float(np.linalg.norm((shared - predicted)[:, [0, 2]], axis=1).max()), 5
        )
    for k, (label, side, _, stroke) in enumerate(refs):
        if stroke is None:
            for goals in (pen.get("目标深度", {}), pen.get("护片", {}).get("原目标", {})):
                if label in goals:
                    j = int(side < 0)
                    goals[label][j] = round(float(goals[label][j] + p[k, 1] - observed[k, 1]), 7)
    transfer_windows(pen, old, target)
    shape["函数面"] = target
    out = dict(
        落点=len(refs),
        复核点=len(lines) * len(tests),
        补点=added,
        随形偏差mm=round(float(projected.max()), 5),
        原位偏差mm=round(float(fixed.max()), 5),
        随形回投差mm=round(float(error.max()), 5),
        **density,
    )
    if verbose:
        out.update(
            原格=old["格数"],
            目标格=target["格数"],
            落点回投峰mm=round(float(error[: len(refs)].max()), 8),
            分层原位峰mm={
                name: round(float(max(fixed[k] for k, r in enumerate(refs) if r[0] == name)), 5)
                for name, _, _, _ in refs
            },
        )
    return out


PROPORTIONS = dict(下脸高度="lower_face_height", 颏部长度="chin_length", 颏部宽度="chin_width",
                   颏部圆度="chin_roundness", 颏部支撑="chin_support", 颌宽="jaw_width", 口位高度="mouth_height", 鼻突高度="nose_height")


def change_proportions(pen, edits, shape=None, *, positions=None):
    """Store cumulative offsets. Translate complete layer groups, never individual lip samples."""
    from morpheion_core.head_profile import shifts, validate

    old = pen.get("head_proportions", {})
    new = dict(old)
    for label, delta in edits.items():
        key = PROPORTIONS[label]
        new[key] = round(new.get(key, 0) + delta, 7)
    # Judge nasal/labial clearance on the requested final positions, including
    # coordinated vertical moves on short blanks that cannot be made in isolation.
    if positions:
        _add_positions(new, positions)
    validate(new)
    layers = {layer["名称"]: layer for layer in pen["雕刻"]}
    check(EYE | LIP | NOSE | {"下巴", "颧颊"} <= layers.keys(), "需要完整头面层")
    check(not pen.get("护片"), "调整比例前请先撤回护片")
    params = shape["函数面"]["参数"] if shape and blank_offsets(shape) else None
    before, after = shifts(old, params), shifts(new, params)
    delta = {k: after[k] - before[k] for k in before}
    affected = {key for key, value in delta.items() if value}
    if "鼻突高度" in edits:
        affected |= {"鼻尖", "鼻翼"}
    if edits.keys() & {"颏部宽度", "颏部圆度", "颏部支撑", "颌宽"}:
        affected.add("下巴")
    check(not affected.intersection(pen.get("目标深度", {})), "先用 --release 释放受影响的锁定落点")
    for name, side, point, stroke in contacts(pen):
        if delta.get(name):
            point[1] = round(point[1] + delta[name], 7)
    # Keep the tip and alae coupled without moving the nasal root. Repeated edits act on the actual current relief.
    if "鼻突高度" in edits:
        for name, gain in (("鼻尖", 1), ("鼻翼", .2)):
            layer = layers[name]
            check(layer.get("强度", 1) > 0, "鼻层强度为零，请先恢复强度")
            for local in [layer] + ([layer["对侧"]] if "对侧" in layer else []):
                stamp = local["笔"][0]
                stamp["深度"] = round(stamp["深度"] + gain * edits["鼻突高度"] / layer.get("强度", 1), 7)
                check(stamp["深度"] > 0, "鼻部凸起不能反转")
    pen["head_proportions"] = new
    return new


def _add_positions(profile, positions):
    for label, delta in positions.items():
        key = POSITIONS[label]
        value = round(profile.get(key, 0) + number(delta, -LIMITS[label], LIMITS[label], label), 7)
        if value:
            profile[key] = value
        else:
            profile.pop(key, None)


def change_features(pen, options, shape=None):
    """Make a single coordinated change in the local frame of each feature."""
    for key, value in options.items():
        number(value, -LIMITS[key], LIMITS[key], key)
    names = set()
    if options.keys() & {"眼距", "眼宽", "眼尾"}:
        names |= EYE
    if "眼位高度" in options:
        names |= FEATURE_GROUPS["eyes"]
    if options.keys() & {"口宽", "嘴角"}:
        names |= LIP
    if options.keys() & {"鼻宽", "鼻位高度"}:
        names |= NOSE
    check(
        not names.intersection(pen.get("目标深度", {})) and "护片" not in pen,
        "请先释放相关落点或撤回护片，再联动五官",
    )
    layers = {l["名称"]: l for l in pen["雕刻"]}
    check(names <= layers.keys(), "五官联动需要对应的完整头面层")
    moved = options.keys() & POSITIONS.keys()
    if moved:
        from morpheion_core.head_profile import shifts, validate

        profile = dict(pen.get("head_proportions", {}))
        _add_positions(profile, {label: options[label] for label in sorted(moved)})
        params = shape["函数面"]["参数"] if shape and blank_offsets(shape) else None
        shifts(validate(profile), params)
    refs = [r for r in contacts(pen) if r[0] in names]
    coords = []
    transforms = []

    def local(label, side):
        layer = layers[label]
        return layer.get("对侧", layer) if side < 0 else layer

    def span(label, side):
        path = local(label, side)["笔"][0].get("线")
        check(path and path[-1][0] - path[0][0] > 10, "联动需要有效的" + label + "曲线")
        return path[0][0], path[-1][0]

    for label, side, point, _ in refs:
        x, z = point[:2]
        dx = dz = 0
        if label in EYE:
            lo, hi = span("上睑", side)
            shift = options.get("眼距", 0) / 2
            dz = options.get("眼尾", 0) / (hi - lo)
            scale = 1 + options.get("眼宽", 0) / (hi - lo)
            mid = (lo + hi) * 0.5
            dx = shift + (x - mid) * (scale - 1)
            z += dz * (x - lo)
            if label in FEATURE_GROUPS["eyes"]:
                z += options.get("眼位高度", 0)
        elif label in LIP:
            lo, hi = span("唇缝", side)
            mid = (lo + hi) * 0.5
            scale = 1 + options.get("口宽", 0) / (hi - lo)
            dx = (x - mid) * (scale - 1)
            lift = options.get("嘴角", 0) * 4 / (hi - lo) ** 2
            z += lift * (x - mid) ** 2
            dz = 2 * lift * (x - mid)
        else:
            mid = side * layers["鼻尖"]["落点"][0]
            half = local("鼻翼", side)["落点"][0] - mid
            check(half > 4, "鼻翼过近，先复查基准")
            scale = 1 + options.get("鼻宽", 0) / (2 * half)
            z += options.get("鼻位高度", 0)
            dx = (x - mid) * (scale - 1)
        coords.append([x + dx, z])
        transforms.append([[scale, dz], [0.0, 1.0]])
    write_points(refs, np.asarray(coords), np.asarray(transforms))
    if moved:
        if profile:
            pen["head_proportions"] = profile
        else:
            pen.pop("head_proportions", None)
    return len(names)
