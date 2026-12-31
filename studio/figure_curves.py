"""Station-aligned envelopes from real mesh cuts. All output distances in current units."""

from collections import Counter, defaultdict
import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.body_scan import component, extrema, mesh_reader, arm_join
from morpheion_agentkit.profile_field import segments
from figure_io import mesh, samples, publish, number
from figure_stats import csv_save
from storage import sha

LIMBS = {"上臂": "肩肘", "前臂": "肘腕", "大腿": "髋膝", "小腿": "膝踝"}
XY = ("右", "左", "前", "后")
MODES = ("臀宽等比", "胸臀对齐")
LABELS = ("宽", "厚")
PALM = "掌面等比"


def edges(section, origin, factor):
    if section["状态"] != "闭环":
        return section["状态"]
    result = [(section[key] - origin[j // 2]) * factor for j, key in enumerate(XY)]
    return [round(float(x), 6) for x in result]


def mask_caps(values, stations=None):
    """Reject simultaneous rapid collapse along both diameters directly next to a gap."""
    n = len(values)
    irregular = stations is not None and n > 2 and np.ptp(np.diff(stations)) > 1e-10
    radius = n if irregular else max(2, round((n - 1) * 0.05))
    altered = list(values)
    for sign in [-1, 1]:
        for i, row in enumerate(values):
            if (
                not isinstance(row, list)
                or not 0 <= i + sign < n
                or not isinstance(values[i + sign], str)
            ):
                continue
            # Require a missing stretch, not an isolated bad station at a real fold.
            if not 0 <= i + 2 * sign < n or not isinstance(values[i + 2 * sign], str):
                continue

            def size(a):
                return np.array([a[1] - a[0], a[3] - a[2]])

            for d in range(1, radius + 1):
                j = i - sign * d
                if not 0 <= j < n or not isinstance(values[j], list):
                    break
                if irregular and abs(stations[j] - stations[i]) > 0.05 + 1e-12:
                    break
                ref = size(values[j])
                if np.all(size(row) < 0.6 * ref):
                    for t in range(d):
                        k = i - sign * t
                        if np.all(size(values[k]) < 0.92 * ref):
                            altered[k] = "疑似截面封口"
    return altered


def cut_limb(v, f, p, q, side, stations, current, *, palm=None):
    axis = np.subtract(q, p)
    length = float(np.linalg.norm(axis))
    check(length > 1e-7, "骨段长度为零")
    axis = axis / length
    sign = 1 if side == "左" else -1
    normal = np.array([0.0, 1.0, 0.0])
    extra = {}
    if palm is not None:
        if not {"食指根", "中指根", "小指根"} <= palm.keys():
            return None, "缺少掌面指根"
        span = np.subtract(palm["小指根"], palm["食指根"])
        finger = np.subtract(palm["中指根"], q)
        a, b = np.linalg.norm(span), np.linalg.norm(finger)
        if min(a, b) < 1e-7:
            return None, "掌面标点重合"
        normal = sign * np.cross(span / a, finger / b)
        if np.linalg.norm(normal) < 0.15:
            return None, "掌面标点近共线"
        normal /= np.linalg.norm(normal)
        cosine = axis @ (finger / b)
        if cosine < 0.15:
            return None, "掌轴过度偏折"
        extra["掌轴夹角度"] = float(np.degrees(np.arccos(min(1, cosine))))
    posterior = normal - axis * (axis @ normal)
    norm = np.linalg.norm(posterior)
    if norm < 0.15:
        return None, "掌面投影退化" if palm is not None else "骨轴近乎平行前后轴"
    posterior /= norm
    lateral = np.cross(axis, posterior) * sign
    extra["外向" if palm is None else "小指向"] = lateral.tolist()
    extra["后向" if palm is None else "掌心向"] = posterior.tolist()
    # Use a common numerical scale before welding section endpoints.
    basis = np.stack([lateral, posterior, axis])
    local = (v - p) @ basis.T * (100 / length)
    keep = np.ones(len(f), bool)
    span_z = (min(stations) * 100, max(stations) * 100)
    for j, (lo, hi) in enumerate([(-42, 42), (-42, 42), span_z]):
        a = local[f, j]
        keep &= (a.max(1) >= lo) & (a.min(1) <= hi)
    idx, fi = np.unique(f[keep], return_inverse=True)
    local, f = local[idx], fi.reshape(-1, 3)
    z = local[f, 2]
    lo, hi = z.min(1), z.max(1)
    values = []
    unit = (current or length) / 100
    for t in stations:
        h = t * 100
        candidates = f[(lo <= h) & (hi > h)]
        lines = segments(local, candidates, h - local[:, 2])
        r = component(lines[:, :, :2], 0, center_y=0)
        # Cropping does not authorize measuring a fused limb and torso.
        if any(abs(r.get(k, 0)) >= 42 for k in XY):
            values.append("超出骨段取样窗")
        else:
            values.append(edges(r, [0, 0], unit))
    return dict(
        原长=length,
        起点=p,
        终点=q,
        轮廓=mask_caps(values, stations),
        **extra,
    ), None


def torso(read, marks, stations, mode, base, border):
    C, H = marks["胸厚"], marks["臀厚"]
    width = H["宽"]
    origin = [(H["左"] + H["右"]) / 2, H["中轴"]]
    gap = C["高"] - H["高"]
    check(gap > 0 and width > 0, "躯干锚点次序错误")
    factor = base["原宽"] / width if base else 1.0
    # The second registration preserves the torso's relative height at each station.
    step = base["原长"] / factor if base and mode == MODES[0] else gap
    values = []
    for t in stations:
        h = t * step
        if h < -0.16 * gap or h > 1.14 * gap:
            values.append("超出胸臀范围")
            continue
        if border and H["高"] + h > border["末站"]:
            values.append("疑似接臂")
            continue
        r = read(H["高"] + h)
        values.append(edges(r, origin, factor))
    # The actual displayed span can extend beyond the landmark search window.
    upper = [
        dict(高=float(t * step * factor), 宽=r[1] - r[0]) if isinstance(r, list) else {}
        for t, r in zip(stations, values)
        if t * step > 0.65 * gap
    ]
    limit = arm_join(upper, width * factor)
    if limit:
        values = [
            "疑似接臂" if isinstance(a, list) and t * step * factor > limit["末站"] else a
            for t, a in zip(stations, values)
        ]
    return dict(
        原长=gap,
        原宽=width,
        原点=[*origin, H["高"]],
        截面跨度=step,
        轮廓=values,
        标点={
            k: dict(高度=s["高"], 位置=(s["高"] - H["高"]) / step, 状态=s["状态"])
            for k, s in marks.items()
            if not border or s["高"] <= border["末站"]
        },
    )


def chord(row, grid, bounds):
    """Outward height along each section axis, not distance normal to the chord."""
    i, j = (int(np.argmin(abs(grid - t))) for t in bounds)
    data = row["轮廓"][i : j + 1]
    if any(isinstance(x, str) for x in data):
        return dict(缺测="弦段内缺站")
    if any(i < k <= j for k in row["断开"]):
        return dict(缺测="弦段内跳变")
    if j - i < 2:
        return dict(缺测="弦段内无中间站")
    a = np.asarray(data)
    t = (grid[i : j + 1] - grid[i]) / (grid[j] - grid[i])
    delta = (a - a[0] - t[:, None] * (a[-1] - a[0])) * [-1, 1, -1, 1]
    sizes = a[:, 1::2] - a[:, ::2]
    heights = np.maximum(delta.max(0).round(6), 0.0)
    return dict(
        端站=[i, j],
        弦高=heights.tolist(),
        弦峰站=[int(i + k) if h else None for k, h in zip(delta.argmax(0), heights)],
        宽厚峰=sizes.max(0).round(6).tolist(),
        宽厚峰站=(i + sizes.argmax(0)).tolist(),
    )


def options(cfg, items):
    n = cfg.get("站数", 101)
    check(type(n) is int and 21 <= n <= 241, "站数须为 21 至 241 的整数")
    minimum = cfg.get("最少组数", 1)
    check(type(minimum) is int and 1 <= minimum < len(items), "组数下限有误")
    row = items[0][0]
    sides = cfg.get("侧别", list(row.get("关节", {})) or ["左", "右"])
    parts = cfg.get(
        "部位",
        (["躯干"] if "锚高" in row else [])
        + [
            name
            for name, pair in LIMBS.items()
            if any(set(pair) <= set(p) for p in row.get("关节", {}).values())
        ],
    )
    for arr, pool in [(sides, ("左", "右")), (parts, ["躯干", *LIMBS])]:
        check(
            type(arr) is list
            and arr
            and len(set(arr)) == len(arr)
            and all(k in pool for k in arr),
            "部位或侧别无效",
        )
    palm = cfg.get("掌面配准", False)
    check(type(palm) is bool and (not palm or "前臂" in parts), "掌面配准仅用于前臂")
    spans, offsets = cfg.get("弦段", {}), cfg.get("距远端", {})
    for opt in [spans, offsets]:
        check(
            isinstance(opt, dict) and opt.keys() <= (set(parts) & LIMBS.keys()),
            "需指定已选骨段",
        )
        for vals in opt.values():
            check(
                type(vals) is list and 1 <= len(vals) <= 12 and all(map(number, vals)),
                "测站须为 1 至 12 个数",
            )
    for vals in spans.values():
        check(len(vals) == 2 and 0 <= vals[0] < vals[1] <= 1, "弦段需在骨长 0 至 1 之间递增")
    series = []
    for k in parts:
        if k == "躯干":
            # Include the hip and chest stations exactly on the default grid.
            margin = max(1, round((n - 1) * 0.1))
            grid = (np.arange(n) - margin) / (n - 1 - 2 * margin)
            series.extend([(k, mode, grid) for mode in MODES])
        else:
            for s in sides:
                if set(LIMBS[k]) <= set(row.get("关节", {}).get(s, {})):
                    grid = np.linspace(0, 1, n)
                    if k in spans or k in offsets:
                        a, z = (row["关节"][s][key] for key in LIMBS[k])
                        length = np.linalg.norm(np.subtract(z, a))
                        check(length > 1e-7, "骨段长度为零")
                        extra = np.array(offsets.get(k, [])) / length
                        check(np.all(abs(extra) <= 0.3), "距远端超出骨长的 30%")
                        grid = np.unique(np.r_[grid, spans.get(k, []), 1 + extra].round(12))
                    mode = PALM if palm and k == "前臂" else "骨长等比"
                    series.append((s + k, mode, grid))
                else:
                    check("侧别" not in cfg, "当前缺少所选骨段 " + s + k)
            check(any(key[1:] == k for key, _, _ in series), "当前无可用骨段 " + k)
    return series, minimum


def group(block, metadata, minimum):
    rows = block["读数"]
    cur = rows[0]["轮廓"]
    n = len(cur)
    medians = []
    counts = []
    paired = 0
    for j in range(n):
        series = defaultdict(list)
        for r, m in zip(rows[1:], metadata[1:]):
            a = r["轮廓"][j]
            if isinstance(a, list):
                if isinstance(cur[j], list):
                    paired += 1
                if not m["仅单看"]:
                    series[m["分组"]].append(a)
        counts.append(len(series))
        if len(series) < minimum:
            medians.append(None)
        else:
            mids = [np.median(vals, axis=0) for vals in series.values()]
            medians.append(np.median(mids, axis=0).round(6).tolist())
    peak = {}
    for j, (a, b) in enumerate(zip(cur, medians)):
        if not isinstance(a, list) or b is None:
            continue
        for k, i in zip(LABELS, (0, 2)):
            diff = (a[i + 1] - a[i]) - (b[i + 1] - b[i])
            if k not in peak or abs(diff) > abs(peak[k]["差"]):
                peak[k] = dict(站=j, 差=diff)
    block.update(分组中位=medians, 组数=counts, 可比站对=paired, 差异峰=peak)
    return paired


def calculate(recipe):
    mark = sha(recipe)
    cfg, items = samples(recipe, "部位 侧别 站数 最少组数 掌面配准 弦段 距远端", "仅单看")
    series, minimum = options(cfg, items)
    blocks = [dict(部位=k, 配准=mode, 站位=grid.tolist(), 读数=[]) for k, mode, grid in series]
    metadata = []
    for i, (row, base, info) in enumerate(items):
        check("数据" in row, "轮廓需要网格 " + info["名称"])
        v, f = mesh(row, base, info)
        only = row.get("仅单看", False)
        check(type(only) is bool and not (i == 0 and only), "仅单看限参照样本")
        info.update(仅单看=only)
        metadata.append(info)
        marks = border = None
        if any(b["部位"] == "躯干" for b in blocks) and "锚高" in row:
            reader = mesh_reader(v, f, row.get("中线", 0))
            landmark = extrema(reader, row["锚高"])
            info.update(锚高=row["锚高"], 中线=row.get("中线", 0), 提示=landmark["提示"])
            border = landmark["接臂边界"]
            if border:
                info["接臂边界"] = border
            if {"胸厚", "臀厚"} <= landmark["标点"].keys():
                marks = landmark["标点"]
        for b, (part, mode, grid) in zip(blocks, series):
            result = None
            first = b["读数"][0] if i else None
            if part == "躯干":
                reason = "未提供胸臀锚高" if "锚高" not in row else "定位站缺测"
                if marks is not None:
                    if (
                        border
                        and marks["胸厚"]["高"] > border["末站"]
                        and (mode == MODES[1] or not i)
                    ):
                        reason = "胸厚站疑似接臂"
                    else:
                        result = torso(reader, marks, grid, mode, first, border)
            else:
                reason = "缺少对应关节"
                side = part[0]
                joints = row.get("关节", {}).get(side, {})
                a, z = LIMBS[part[1:]]
                if a in joints and z in joints:
                    result, reason = cut_limb(
                        v,
                        f,
                        joints[a],
                        joints[z],
                        side,
                        grid,
                        first["原长"] if i else None,
                        palm=joints if mode == PALM else None,
                    )
            if result is None:
                result = dict(轮廓=[reason] * len(grid))
            missing = Counter(v for v in result["轮廓"] if isinstance(v, str))
            # Keep sudden changes visible as raw values, but do not draw a connecting
            # segment across a large unverified step in the outer envelope.
            c = first if first else result
            unit = c.get("原宽", c.get("原长", 0))
            breaks = []
            for k, (x, y) in enumerate(zip(result["轮廓"], result["轮廓"][1:]), 1):
                spacing = float(grid[k] - grid[k - 1]) * c.get("原长", 0)
                if (
                    isinstance(x, list)
                    and isinstance(y, list)
                    and max(abs(a - z) for a, z in zip(x, y)) > max(unit * 0.09, spacing * 4)
                ):
                    breaks.append(k)
            result.update(
                缺站=dict(missing), 有效=len(grid) - sum(missing.values()), 断开=breaks
            )
            if i == 0:
                check(result["有效"] > 0, "当前没有有效截面 " + part + " " + str(dict(missing)))
                if part[1:] in cfg.get("距远端", {}):
                    b["距远端"] = [
                        int(np.argmin(abs(grid - 1 - d / result["原长"])))
                        for d in cfg["距远端"][part[1:]]
                    ]
            if part[1:] in cfg.get("弦段", {}):
                result["弦段"] = chord(result, grid, cfg["弦段"][part[1:]])
            b["读数"].append(result)
    total = sum(group(b, metadata, minimum) for b in blocks)
    check(total > 0, "当前与参照没有同站有效截面")
    check(sha(recipe) == mark, "配方在计算期间变化")
    return dict(版本="5.11.29", 配方摘要=mark, 最少组数=minimum, 样本=metadata, 剖面=blocks)


def records(result):
    palm = any(b["配准"] == PALM for b in result["剖面"])
    yield [
        "部位",
        "配准",
        "样本",
        "量纲",
        "序号(从0)",
        "相对位置",
        "原始Z或离起点距离",
        "原始单位",
        "状态",
        "内或右或拇指侧" if palm else "内或右",
        "外或左或小指侧" if palm else "外或左",
        "前或手背" if palm else "前",
        "后或掌心" if palm else "后",
        "宽",
        "厚",
        "该站有效组",
    ]
    meta = result["样本"]
    for b in result["剖面"]:
        for r, m in zip(
            b["读数"] + [dict(轮廓=b["分组中位"])], meta + [dict(名称="组中线", 单位="")]
        ):
            for j, (t, a) in enumerate(zip(b["站位"], r["轮廓"])):
                z = ""
                if "原长" in r:
                    z = r["原点"][2] + t * r["截面跨度"] if "原点" in r else t * r["原长"]
                ok = isinstance(a, list)
                vals = [*a, a[1] - a[0], a[3] - a[2]] if ok else [""] * 6
                yield [
                    b["部位"],
                    b["配准"],
                    m["名称"],
                    meta[0]["单位"],
                    j,
                    t,
                    z,
                    m["单位"],
                    "闭环" if ok and z != "" else ("组中线" if ok else a or "不足组数"),
                    *vals,
                    b["组数"][j],
                ]


def run(recipe, dest):
    report = calculate(recipe)
    csv_save(dest / "contour.csv", records(report))
    publish(dest, report, "曲线对标")
    return report, dict(
        样本=len(report["样本"]),
        剖面=len(report["剖面"]),
        可比站对=sum(b["可比站对"] for b in report["剖面"]),
    )


def example(where):
    from scan_cli import sample
    from figure_io import save

    configs = []
    for i, (name, scale, sx) in enumerate(
        [("试样", 1, 1), ("小比例", 0.7, 1), ("宽版", 1.1, 1.18)]
    ):
        v, f = sample()
        pts = {}
        for side, s in zip("左右", (1, -1)):
            pts[side] = {}
            for x, symbols, r in [(48, "肩肘腕", 0.25), (83, "髋膝踝", 0.36)]:
                # Offset cones exercise the bone-centred selection in a multi-part mesh.
                p, q = sample()
                p[:, 0] = p[:, 0] * r + s * x
                p[:, 1] = p[:, 1] * r
                f = np.vstack((f, q + len(v)))
                v = np.vstack((v, p))
                pts[side].update(
                    {
                        k: [s * x * scale * sx, 0, z * scale]
                        for k, z in zip(symbols, [95, 54, 10])
                    }
                )
        path = where / f"mesh{i}.npz"
        np.savez(path, v=v * [scale * sx, scale, scale], f=f)
        configs.append(
            dict(
                名称=name,
                锚高=[80 * scale, 50 * scale, 20 * scale],
                关节=pts,
                数据=path.name,
                数据摘要=sha(path),
            )
        )
    save(where / "recipe.json", dict(当前=configs[0], 参照=configs[1:], 站数=61))
