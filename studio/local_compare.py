"""Batch checks of an isolated edit at one or more matched poses."""

import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.local_guard import Protection, xyz
from figure_io import read, save, publish, label, keys, number
from figure_stats import csv_save
from storage import sha


def arrays(base, name, signature):
    source = base / name
    check(sha(source) == signature, "输入摘要已变 " + str(name))
    with np.load(source, allow_pickle=False) as z:
        result = {k: z[k] for k in z.files}
    check(sha(source) == signature, "读取时发生改动 " + str(name))
    return result


def topology(spec, base):
    data = arrays(base, spec["拓扑"], spec["拓扑摘要"])
    keys(data, "loops sizes target locked f")
    if "f" in data:
        f = data["f"]
        check(
            "loops" not in data
            and "sizes" not in data
            and f.ndim == 2
            and f.shape[1] in (3, 4),
            "f 必须是三角面或四边面数组",
        )
        return f.ravel(), np.full(len(f), f.shape[1], int), data
    return data["loops"], data["sizes"], data


def layers(items):
    check(type(items) is list and all(type(x) is dict for x in items), "控制需为对象列表")
    if not any("层" in x for x in items):
        return []
    names = list(dict.fromkeys(label(x.get("层")) for x in items))
    check(len(names) == 2, "分层取样需为每个控制指定层名，合计两层")
    return names


def pair(item, base, loops, sizes, groups):
    keys(item, "时刻 名称 姿态 数据 摘要 复原误差 原始值 前 后 前摘要 后摘要")
    if "数据" in item:
        check(not any(k in item for k in ("前", "后", "前摘要", "后摘要")), "点对与双文件互斥")
        d = arrays(base, item["数据"], item["摘要"])
        keys(d, "a b x y na nb" if groups else "a b na nb")
        check(not groups or {"x", "y"} <= d.keys(), "分层取样缺少单层状态")
        return d["a"], d["b"], d.get("x"), d.get("y"), d.get("na"), d.get("nb")
    check(not groups, "分层取样需要同帧四组坐标")
    check("摘要" not in item, "双文件应分列前后摘要")
    vs = []
    for k in ["前", "后"]:
        d = arrays(base, item[k], item[k + "摘要"])
        keys(d, "v f")
        f = d["f"]
        check(
            f.ndim == 2
            and f.dtype.kind in "iu"
            and len(f) == len(sizes)
            and np.array_equal(f.ravel(), loops)
            and (sizes == f.shape[1]).all(),
            "前后多边形面序或点号不符",
        )
        vs.append(d["v"])
    return vs[0], vs[1], None, None, None, None


def contributions(g, groups, a, b, x, y):
    """Two conditional differences per control group, in the same world frame."""
    a, b, x, y = (xyz(v, g.n) for v in (a, b, x, y))
    tests = []
    for i, (single, other) in enumerate(((x, y), (y, x))):
        for state, start, end in (("前", a, single), ("后", other, b)):
            test = g.evaluate(start, end)
            test.update(
                层=groups[i],
                固定层=groups[1 - i],
                固定值=state,
                预览=overview(g, start, end, test),
            )
            tests.append(test)
    # Subtract vectors before taking norms. Opposite displacements can have equal peaks.
    residual = (b - x) - (y - a)
    magnitude = np.linalg.norm(residual, axis=1)
    check(np.isfinite(magnitude).all(), "联动位移无效")
    zones = {}
    for name, ids in g.parts.items():
        if not len(ids):
            continue
        moved = int((magnitude[ids] >= g.rules["最小响应"]).sum())
        hits = [q["区域"][name]["响应点"] for q in tests]
        notes = []
        for i in (0, 2):
            lo, hi = hits[i : i + 2]
            layer, fixed = tests[i]["层"], tests[i]["固定层"]
            if not (lo or hi):
                notes.append(f"{layer} 未达响应阈值，无法判断依赖")
            elif moved and bool(lo) != bool(hi):
                state = "后" if hi else "前"
                notes.append(f"{layer} 仅在 {fixed} 取{state}值时有响应")
        if moved:
            notes.append("存在联动，无法唯一分摊")
        elif not notes:
            notes.append("本姿势未检出联动")
        zones[name] = dict(
            响应点=moved, 位移峰=g.peak(magnitude[ids], ids, 向量=residual[ids]), 判读=notes
        )
    return dict(对照=tests, 联动=zones)


def layer_rows(report):
    yield [
        "姿势",
        "时刻",
        "区域",
        "切换层",
        "固定层",
        "固定值",
        "响应点",
        "峰值mm",
        "峰点号",
        "判读",
    ]
    for r in report["姿势"]:
        data = r["分层"]
        for name, zone in data["联动"].items():
            for q in data["对照"] + [None]:
                v = q["区域"][name] if q else zone
                peak = v["位移峰"]
                yield [
                    r["名称"],
                    r["时刻"],
                    name,
                    q["层"] if q else "联动",
                    q["固定层"] if q else "",
                    q["固定值"] if q else "",
                    v["响应点"],
                    peak["值"],
                    peak["点号"][0],
                    "" if q else "。".join(zone["判读"]),
                ]


def overview(g, a, b, result):
    # Equal spacing in vertex ID provides a reproducible preview. All peaks are retained.
    def subset(ids, n):
        return ids[np.linspace(0, len(ids) - 1, n, dtype=int)] if len(ids) > n else ids

    peaks = []
    for d in result["区域"].values():
        if d["位移峰"] and d["位移峰"]["值"] > 0:
            peaks.extend(d["位移峰"]["点号"])
    for r in result["拦截"] + result["提示"]:
        peaks.extend(r["峰值"]["点号"])
    for r in result["几何"].values():
        for k in ["转角峰", "伸缩峰", "新增折角峰"]:
            if r[k]:
                peaks.extend(r[k]["点号"])
    ids = np.unique(
        np.concatenate(
            [subset(g.target, 2700), subset(g.parts["邻环"], 1000), np.array(peaks, int)]
        )
    )
    # Keep positions in mm, write the display layer at 0.01 mm and deltas at 0.001 mm.
    return (
        np.column_stack(
            [ids, g.distance[ids], np.rint(a[ids] * 100), np.rint((b[ids] - a[ids]) * 1000)]
        )
        .astype(np.int64)
        .tolist()
    )


def analyze(recipe):
    signature = sha(recipe)
    cfg = read(recipe)
    keys(cfg, "名称 拓扑 拓扑摘要 邻环 阈值 帧 来源 内褶 内褶摘要")
    label(cfg["名称"])
    check(type(cfg["帧"]) is list and cfg["帧"], "没有姿势")
    base = recipe.parent
    loops, sizes, data = topology(cfg, base)
    folds = []
    desc = {}
    check(("内褶" in cfg) == ("内褶摘要" in cfg), "内褶需同时给点表和摘要")
    if "内褶" in cfg:
        path = base / cfg["内褶"]
        check(sha(path) == cfg["内褶摘要"], "内褶点表摘要不符")
        spec = read(path)
        keys(spec, "名称 点号 依据摘要")
        folds = spec["点号"]
        check(
            type(folds) is list and folds and sha(path) == cfg["内褶摘要"], "内褶点表为空或变化"
        )
        desc = dict(
            名称=label(spec["名称"]),
            点数=len(folds),
            点表摘要=cfg["内褶摘要"],
            依据摘要=spec.get("依据摘要"),
        )
    source = cfg.get("来源")
    groups = layers(source.get("控制", [])) if isinstance(source, dict) else []
    seen = set()
    frames = []
    g = None
    for row in cfg["帧"]:
        title = label(row["名称"])
        check(number(row["时刻"]) and title not in seen, "时刻不合法或名称重复")
        seen.add(title)
        a, b, x, y, na, nb = pair(row, base, loops, sizes, groups)
        if g is None:
            g = Protection(
                len(a),
                loops,
                sizes,
                data["target"],
                data.get("locked", ()),
                cfg.get("邻环", 2),
                cfg.get("阈值", {}),
                folds,
            )
        r = g.evaluate(a, b, na=na, nb=nb)
        if groups:
            r["分层"] = contributions(g, groups, a, b, x, y)
        view = overview(g, a, b, r)
        r.update(
            名称=title,
            时刻=row["时刻"],
            预览=view,
            输入摘要=[row["摘要"]] if "摘要" in row else [row["前摘要"], row["后摘要"]],
        )
        if "复原误差" in row:
            error = row["复原误差"]
            check(number(error) and 0 <= error <= 0.0005, "取样记录的复原误差超标")
            r["复原误差"] = error
        for k in ("姿态", "原始值"):
            if k in row:
                r[k] = row[k]
        frames.append(r)
    check(sha(recipe) == signature, "配方在检查期间有改动")
    response = sum(r["区域"]["目标"]["响应点"] > 0 for r in frames)

    def count(key):
        return sum(
            bool(r[key]) or any(t[key] for t in r.get("分层", {}).get("对照", []))
            for r in frames
        )

    blocked, notes = count("拦截"), count("提示")
    status = "拦截" if blocked else ("无响应" if not response else "保护通过")
    peaks = {}
    for part in g.parts:
        if not len(g.parts[part]):
            continue
        r = max(frames, key=lambda r: r["区域"][part]["位移峰"]["值"])
        peaks[part] = dict(姿势=r["名称"], **r["区域"][part]["位移峰"])
    result = dict(
        版本="5.11.30",
        名称=cfg["名称"],
        来源=cfg.get("来源", {}),
        配方摘要=signature,
        拓扑摘要=cfg["拓扑摘要"],
        内褶=desc,
        邻环=g.rings,
        阈值=g.rules,
        点数=g.n,
        面数=len(g.s),
        边数=len(g.edges),
        位移峰=peaks,
        结论=status,
        有响应姿势=response,
        拦截姿势=blocked,
        有提示姿势=notes,
        姿势=frames,
    )
    if groups:
        result["目标联动姿势"] = [
            r["名称"] for r in frames if r["分层"]["联动"]["目标"]["响应点"]
        ]
    return result


def records(report):
    yield [
        "姿势",
        "时刻",
        "区域",
        "点数",
        "响应点",
        "位移峰mm",
        "峰点号",
        "转角峰°",
        "伸缩峰%",
        "新增折角峰°",
        "拦截数",
        "提示数",
    ]

    def value(r, k):
        return (r.get(k) or {}).get("值")

    for s in report["姿势"]:
        for key in ["目标", "接边", "邻环", "区外", "保护"]:
            a = s["区域"].get(key, {})
            geom = "内部" if key == "目标" else key
            g = s["几何"].get(geom, {})
            peak = a.get("位移峰") or {}
            yield [
                s["名称"],
                s["时刻"],
                key,
                a.get("点数"),
                a.get("响应点"),
                peak.get("值"),
                peak.get("点号", [None])[0],
                value(g, "转角峰"),
                value(g, "伸缩峰"),
                value(g, "新增折角峰"),
                *[
                    sum(z["数量"] for z in s[q] if z["区域"] in [key, geom])
                    for q in ["拦截", "提示"]
                ],
            ]


def run(recipe, dest):
    report = analyze(recipe)
    csv_save(dest / "protect.csv", records(report))
    csv_save(
        dest / "location.csv",
        [["姿势", "处理", "区域", "检查", "数量", "最大", "点号", "面号", "原值", "新值"]]
        + [
            [
                frame["名称"]
                + (
                    f" · {sample['层']}（{sample['固定层']}取{sample['固定值']}）"
                    if sample is not frame
                    else ""
                ),
                category,
                alarm["区域"],
                alarm["检查"],
                alarm["数量"],
                alarm["峰值"]["值"],
                " ".join(map(str, alarm["峰值"]["点号"])),
                *[alarm["峰值"].get(k) for k in ("面号", "前", "后")],
            ]
            for frame in report["姿势"]
            for sample in [frame, *frame.get("分层", {}).get("对照", [])]
            for category in ("拦截", "提示")
            for alarm in sample[category]
        ],
    )
    extra = {}
    shaded = [r for r in report["姿势"] if "着色" in r]
    if shaded:
        rows = [["姿势", "区域", "有效面边", "缺测面边", "新增峰度", "前度", "后度", "面号", "点号"]]
        for row in shaded:
            for zone, data in row["着色"]["区域"].items():
                peak = data["新增峰"] or {}
                rows.append([
                    row["名称"], zone, data["有效面边"], data["缺测面边"],
                    *[peak.get(k) for k in ("值", "前", "后", "面号")],
                    " ".join(map(str, peak.get("点号", []))),
                ])
        csv_save(dest / "shading.csv", rows)
        extra["着色姿势"] = len(shaded)
    if "分层" in report["姿势"][0]:
        csv_save(dest / "layers.csv", layer_rows(report))
        extra["目标联动姿势"] = report["目标联动姿势"]
    publish(dest, report, "局部保护")
    return report, dict(
        **extra,
        姿势数=len(report["姿势"]),
        **{k: report[k] for k in ("结论", "有响应姿势", "拦截姿势", "有提示姿势")},
    )


def example(folder):
    x, y = np.meshgrid(np.arange(-16, 17), np.arange(-16, 17))
    x, y = x.ravel(), y.ravel()
    v = np.column_stack([x, np.sin(y * 0.1) * 1.3, y]).astype(float)
    on = np.flatnonzero((x < 16) & (y < 16))
    f = on[:, None] + np.array([0, 1, 34, 33])
    size = np.hypot(x, y)
    weights = np.maximum(1 - (size / 8.0) ** 2, 0) ** 3
    top = folder / "topology.npz"
    np.savez(top, f=f, target=np.flatnonzero(size < 8), locked=np.flatnonzero(size > 18))
    rows = []
    for i, amount in enumerate((0.0, 0.7, 1.3, 0.4)):
        b = v.copy()
        b[:, 1] += amount * weights
        file = folder / f"pair{i}.npz"
        np.savez(file, a=v, b=b)
        rows.append(dict(名称=f"试摆 {i + 1}", 时刻=i + 0.5, 数据=file.name, 摘要=sha(file)))
    save(
        folder / "recipe.json",
        dict(名称="局部试修", 拓扑=top.name, 拓扑摘要=sha(top), 邻环=2, 帧=rows),
    )
