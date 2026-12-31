"""Dimensionless group comparisons. Never infer missing surface or stature from a skeleton."""

from collections import defaultdict
import csv
import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.body_scan import chain, mesh_reader, extrema, join_limit
from figure_io import mesh, number, keys, read, samples, save, publish
from storage import sha

LEGACY = (
    "腰宽/臀宽 腰厚/臀厚 胸厚/臀厚 臀厚/臀宽 胸腰高差/胸臀高差 腰厚/臀宽 胸臀高差/臀宽".split()
)
BLOCKS = {
    "骨段": [
        "上臂/前臂",
        "大腿/小腿",
        "肘位",
        "膝位",
        "臂长/腿长",
        "肩髋高差/腿长",
        "肩距/腿长",
        "髋距/腿长",
        "肩距/髋距",
        "肘至指尖/上臂",
    ],
    "围度": ["腰围/臀围", "胸围/臀围", "胸围/腰围", "胸围/臀宽", "腰围/臀宽", "臀围/臀宽"],
    "躯干": LEGACY
    + ["腰至胸向前/臀宽", "腰至胸向后/臀宽", "腰至臀向前/臀宽", "腰至臀向后/臀宽"],
    "全身": [
        "头身数",
        "肩距/身高",
        "肩髋高差/身高",
        "腿长/身高",
        "臂长/身高",
        "髋高/身高",
        "腰高/身高",
        "臀宽/身高",
    ],
}
TYPES = {k: g for g, items in BLOCKS.items() for k in items}


def skeleton(points, heights):
    measures = {}
    dims = {}
    sides = {}
    for side, p in points.items():
        r = chain(p)
        d = {}
        z = {}
        if "臂" in r:
            arm = r["臂"]
            z.update({"上臂/前臂": arm["段比"], "肘位": arm["关节位置"]})
            d.update(上臂=arm["近段"], 前臂=arm["远段"], 臂长=arm["近段"] + arm["远段"])
            if "指尖" in p:
                hand = np.linalg.norm(np.subtract(p["指尖"], p["腕"]))
                check(hand > 0, "手长为零")
                d["手长"] = hand
                z["肘至指尖/上臂"] = (hand + d["前臂"]) / d["上臂"]
        if "腿" in r:
            leg = r["腿"]
            z.update({"大腿/小腿": leg["段比"], "膝位": leg["关节位置"]})
            d.update(大腿=leg["近段"], 小腿=leg["远段"], 腿长=leg["近段"] + leg["远段"])
            if "足底" in heights:
                d["髋高"] = p["髋"][2] - heights["足底"]
        if "臂" in r and "腿" in r:
            d["肩髋高差"] = p["肩"][2] - p["髋"][2]
            z.update({"臂长/腿长": r["臂长比腿长"], "肩髋高差/腿长": r["肩髋高差比腿长"]})
        sides[side] = dict(尺寸=d, 指标=z)
    for family, store in [("尺寸", dims), ("指标", measures)]:
        series = defaultdict(list)
        for s in sides.values():
            for k, v in s[family].items():
                series[k].append(v)
        store.update({k: float(np.mean(vals)) for k, vals in series.items()})
    if len(points) == 2:
        for joint in ["肩", "髋"]:
            if all(joint in p for p in points.values()):
                width = float(
                    np.linalg.norm(np.subtract(points["左"][joint], points["右"][joint]))
                )
                check(width > 0, "同名左右关节点重合")
                dims[joint + "距"] = width
                if "腿长" in dims:
                    measures[joint + "距/腿长"] = width / dims["腿长"]
        if "肩距" in dims and "髋距" in dims:
            measures["肩距/髋距"] = dims["肩距"] / dims["髋距"]
    return measures, dims, sides


def surface(row, base, info):
    if "量形" in row:
        path = base / row["量形"]
        r = read(path)
        info["量形摘要"] = sha(path)
        check(r.get("单位", "mm") == info["单位"], "量形单位与样本不一致")
    elif "锚高" in row:
        v, f = mesh(row, base, info)
        r = extrema(mesh_reader(v, f, row.get("中线", 0)), row["锚高"])
    else:
        return {}, {}, {}, {}
    marks = r["标点"]
    border = join_limit(r)
    warnings = dict(r.get("提示", {}))
    if border:
        info["接臂边界"] = border
    dims = {}
    measures = {}
    state = {}
    for name, station in marks.items():
        check(
            number(station["高"])
            and number(station["前"])
            and number(station["后"])
            and station["后"] > station["前"],
            "标点读数不完整",
        )
        check(
            number(station["宽"])
            and station["宽"] > 0
            and number(station["厚"])
            and station["厚"] > 0,
            "宽厚须为正数",
        )
        check(
            np.isclose(station["厚"], station["后"] - station["前"], atol=1e-5, rtol=1e-6),
            "厚度与前后缘矛盾",
        )
        if border and name.startswith("胸") and station["高"] > border["末站"]:
            warnings[name] = "疑似接臂，剔除此站"
            continue
        state[name] = dict(
            高=station["高"],
            状态=station["状态"],
            宽=station["宽"],
            厚=station["厚"],
            前=station["前"],
            后=station["后"],
        )
        if station["状态"] == "闭环" and "围" in station:
            check(number(station["围"]) and station["围"] > 0, "围长无效")
            state[name]["围"] = station["围"]
    for short, where in [("胸", "胸厚"), ("腰", "腰窄"), ("臀", "臀厚")]:
        if where not in state:
            continue
        s = state[where]
        dims[short + "宽"] = s["宽"]
        if "围" in s:
            dims[short + "围"] = s["围"]
        if "足底" in row.get("标高", {}):
            dims[short + "高"] = s["高"] - row["标高"]["足底"]
    for short, where in [("胸", "胸厚"), ("腰", "腰薄"), ("臀", "臀厚")]:
        if where in state:
            dims[short + "厚"] = state[where]["厚"]
    for k in BLOCKS["围度"] + LEGACY[:4] + ["腰厚/臀宽"]:
        a, b = k.split("/")
        if a in dims and b in dims:
            measures[k] = dims[a] / dims[b]
    if "腰薄" in state and "臀厚" in state:
        D, H = state["腰薄"], state["臀厚"]
        measures["腰至臀向前/臀宽"] = (D["前"] - H["前"]) / H["宽"]
        measures["腰至臀向后/臀宽"] = (H["后"] - D["后"]) / H["宽"]
    if all(n in state for n in ("胸厚", "腰薄", "臀厚")):
        C, D, H = [state[k] for k in ("胸厚", "腰薄", "臀厚")]
        gap = C["高"] - H["高"]
        check(H["高"] < D["高"] < C["高"], "标高顺序异常")
        measures["胸腰高差/胸臀高差"] = (C["高"] - D["高"]) / gap
        measures["胸臀高差/臀宽"] = gap / H["宽"]
        measures["腰至胸向前/臀宽"] = (D["前"] - C["前"]) / H["宽"]
        measures["腰至胸向后/臀宽"] = (C["后"] - D["后"]) / H["宽"]
    return measures, dims, state, warnings


def fingerprint(item):
    row, base, info = item
    h = row.get("标高", {})
    keys(h, "颅顶 颏底 足底")
    check(all(map(number, h.values())), "标高无效")
    heights = [h[k] for k in ("颅顶", "颏底", "足底") if k in h]
    check(all(a > b for a, b in zip(heights, heights[1:])), "颅顶、颏底、足底顺序错误")
    m, d, sides = skeleton(row.get("关节", {}), h)
    surface_metrics, dims, marks, warnings = surface(row, base, info)
    if "锚高" in row:
        info.update(锚高=row["锚高"], 中线=row.get("中线", 0))
    if "臀宽" in marks:
        dims["臀最宽"] = marks["臀宽"]["宽"]
    if "腰薄" in marks and "足底" in h:
        dims["腰薄高"] = marks["腰薄"]["高"] - h["足底"]
    m.update(surface_metrics)
    d.update(dims)
    if "足底" in h and "颅顶" in h:
        height = h["颅顶"] - h["足底"]
        d["身高"] = height
        if "颏底" in h:
            d["头高"] = h["颅顶"] - h["颏底"]
            m["头身数"] = height / d["头高"]
        for k in BLOCKS["全身"][1:]:
            a = k.split("/")[0]
            if a in d:
                m[k] = d[a] / height
    check(m or marks, "缺少可用比例或体表标点 " + info["名称"])
    return dict(**info, 尺寸=d, 指标=m, 标高=h, 分侧=sides, 标点=marks, 提示=warnings)


def distribution(values, current):
    groups = defaultdict(list)
    for g, v in values:
        groups[g].append(v)
    means = {g: float(np.median(v)) for g, v in groups.items()}
    stats = dict(样本数=len(values), 组数=len(means), 当前=current, 分组=means)
    if not means:
        return stats
    a = np.array(list(means.values()))
    for k, v in zip(
        ("最低", "下四分位", "中位", "上四分位", "最高"), np.percentile(a, [0, 25, 50, 75, 100])
    ):
        stats[k] = float(v)
    if current is not None:
        stats["差"] = current - stats["中位"]
        stats["中秩百分位"] = float(((a < current).sum() + 0.5 * (a == current).sum()) / len(a))
    return stats


def compare(rows):
    cur = rows[0]["指标"]
    data = {}
    for k in TYPES:
        vals = [(r["分组"], r["指标"][k]) for r in rows[1:] if k in r["指标"]]
        if k in cur or vals:
            data[k] = dict(类型=TYPES[k], **distribution(vals, cur.get(k)))
    check(any(r["组数"] and "差" in r for r in data.values()), "当前与参照没有同口径指标")
    return data


def csv_save(file, rows):
    with file.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        for row in rows:
            writer.writerow(
                [
                    "'" + x
                    if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@"))
                    else x
                    for x in row
                ]
            )


def run(recipe, dest):
    mark = sha(recipe)
    _, items = samples(recipe)
    rows = [fingerprint(item) for item in items]
    data = compare(rows)
    check(sha(recipe) == mark, "配方在计算期间变化")
    result = dict(版本="5.11.29", 配方摘要=mark, 指标=data, 样本=rows)
    ref = {k: data[k] for k in LEGACY if k in data and data[k]["组数"]}
    if ref:
        save(
            dest / "reference.json",
            dict(
                名称="逐项分组中位数",
                比例={k: r["中位"] for k, r in ref.items()},
                分布={
                    k: {q: r[q] for q in ("下四分位", "中位", "上四分位", "组数")}
                    for k, r in ref.items()
                },
                配方摘要=mark,
            ),
        )
    cols = "当前 中位 差 下四分位 上四分位 最低 最高 组数 样本数 中秩百分位".split()
    csv_save(
        dest / "ratios.csv",
        [["类别", "指标", *cols, *[r["名称"] for r in rows[1:]]]]
        + [
            [v["类型"], k, *[v.get(c) for c in cols], *[r["指标"].get(k) for r in rows[1:]]]
            for k, v in data.items()
        ],
    )
    publish(dest, result, "全身对标")
    return result, dict(
        样本=len(rows),
        指标=len(data),
        已比=sum("差" in v for v in data.values()),
        插件参照=bool(ref),
    )
