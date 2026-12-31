"""Blender observer for a non-persistent brush key on an isolated action sample."""

import numpy as np

from morpheion_agentkit.actuator import install
from morpheion_agentkit.core import check
from morpheion_agentkit.live import Frame, array, self_hits, tree
from morpheion_agentkit.packet import surface_id
from morpheion_agentkit.pose import plan
from morpheion_agentkit.pose_brush import PosePair, drift
from morpheion_agentkit.sight import inspect, prepare
from morpheion_agentkit.surface import mesh_key
from loft_payload import restore
from loft_studio import separate, snapshot, evaluate


def add_key(obj, delta, unit):
    if not obj.data.shape_keys:
        obj.shape_key_add(name="基础", from_mix=False)
    key = obj.shape_key_add(name="临时试笔", from_mix=False)
    base = array(obj.data.shape_keys.reference_key.data, "co", 3).astype(float)
    key.data.foreach_set("co", (base + delta / unit).astype("f").ravel())
    key.value = 0.0
    obj.data.update()
    return key


def openings(windows, boxes, trees, new_boxes, new_trees):
    left = inspect(windows, boxes, trees)
    right = inspect(windows, new_boxes, new_trees)
    out = {}
    for name, a in left.items():
        b = right[name]
        change = np.subtract(b["最大连续宽高mm"], a["最大连续宽高mm"])
        missing = [
            label
            for label, row in (("无笔", a), ("有笔", b))
            if row["状态"] in ("目标缺测", "存在共深") or row["边界截到目标"]
        ]
        out[name] = dict(
            无笔=a, 有笔=b, 可见宽高差mm=None if missing else change.round(6).tolist(), 缺测或截断=missing
        )
    return out


def compare(c, data, options, progress):
    from pose_studio import exercise

    check(
        type(data) is dict
        and set(data) == {"基准", "控制"}
        and type(options) is dict
        and set(options) == {"部件", "笔", "量尺", "视窗"},
        "试笔动作选项无效",
    )
    doc, program = restore(data["基准"]), restore(data["控制"])
    audit, leaks = {}, []
    settings = plan(doc, program, audit=audit, leaks=leaks)
    centers, edits, cases = settings
    name = options["部件"]
    items = {item["名称"]: item for item in doc["部件"]}
    check(type(name) is str and name in items, "缺少试笔部件")
    pair = PosePair(items[name], options["笔"], options["量尺"])
    windows = prepare(options["视窗"], items) if options["视窗"] is not None else {}
    previous = snapshot(c)
    try:
        with separate(c, doc) as group:
            base = evaluate(c, group, distances=False)
            check(
                not base["提示"] and all(not q["求值边界边数"] for q in base["部件"].values()),
                "试笔动作需要通过静态检查的闭合件",
            )
            original = {
                k: array(o.data.vertices, "co", 3).astype(float) * group.unit for k, o in group.parts.items()
            }
            install(group, program, centers, edits)
            obj = group.parts[name]
            key = add_key(obj, pair.delta, group.unit)
            rest_keys = {}
            addresses = {}

            def observe(frame, boxes, trees, detail, weights, rotation):
                if not rest_keys:
                    rest_keys.update({k: mesh_key(frame.surface(o.name)) for k, o in group.parts.items()})
                if not addresses:
                    for k, o in group.parts.items():
                        surface = frame.surface(o.name)
                        addresses[k] = surface_id(surface["v"], surface["f"])
                before = frame.surface(obj.name)
                others = {k: frame.surface(o.name)["v"] for k, o in group.parts.items() if k != name}
                try:
                    key.value = 1.0
                    c.view_layer.update()
                    moved = Frame(c)
                    after = moved.surface(obj.name)
                    result = pair.compare(before, after, edits, weights, rotation.get(name, [0.0, 0.0, 0.0]))
                    result["未过"].extend(k for k in ("静区超差", "求值超差") if k in detail)
                    result["邻件误带"] = []
                    for k, v in others.items():
                        peer = moved.surface(group.parts[k].name)
                        if not np.array_equal(peer["v"], v):
                            result["邻件误带"].append(k)
                            result.setdefault("邻件偏移", {})[k] = drift(
                                peer["v"] - v, np.ones(len(v), bool), 0
                            )
                    if result["邻件误带"]:
                        result["未过"].append("邻件误带")
                    # All other components were checked in the paired base
                    # pose. Reuse their BVHs only after checking their points.
                    posed_trees = trees.copy()
                    posed_boxes = boxes.copy()
                    for part in [name, *result["邻件误带"]]:
                        surface = moved.surface(group.parts[part].name)
                        posed_trees[part] = tree(surface)
                        posed_boxes[part] = surface["v"].min(0), surface["v"].max(0)
                    result["自交"] = self_hits(after, posed_trees[name])
                    result["交叉"] = []
                    for k, other in posed_trees.items():
                        if k == name:
                            continue
                        hits = other.overlap(posed_trees[name])
                        if hits:
                            result["交叉"].append(
                                dict(邻件=k, 交叉对=len(hits), 首对点号=after["f"][hits[0][1]].tolist())
                            )
                    if result["交叉"] or result["自交"]:
                        result["未过"].append("试笔穿插")
                    result["视窗"] = openings(windows, boxes, trees, posed_boxes, posed_trees)
                    if any(r["缺测或截断"] for r in result["视窗"].values()):
                        result["未过"].append("视窗缺测或截断")
                    detail["试笔"] = result
                finally:
                    key.value = 0.0
                    c.view_layer.update()
                check(mesh_key(Frame(c).surface(obj.name)) == mesh_key(before), "试笔关闭后未恢复原姿势")

            progress("同档试笔", len(cases), "档")
            rows = exercise(c, group.scene, doc, program, original, settings, observe=observe)
            check(
                not key.value
                and all(mesh_key(Frame(c).surface(o.name)) == rest_keys[k] for k, o in group.parts.items()),
                "试笔未复位",
            )
    finally:
        check(snapshot(c) == previous, "试笔动作未回位")
    failed = [
        dict(名称=r["名称"], 原因=r["试笔"]["未过"] + (["原动作穿插"] if r["自交"] or r["交叉"] else []))
        for r in rows
        if r["试笔"]["未过"] or r["自交"] or r["交叉"]
    ]
    if leaks:
        failed.append(dict(名称="作用域", 原因=["动作误带"]))
    sampled = {k for _, weights, _ in cases for k, v in weights.items() if v}
    missing = sorted(set(edits) - sampled)
    notes = []
    if not windows:
        notes.append("未指定可见视窗")
    if not pair.gauges:
        notes.append("未指定长宽量尺")
    if missing:
        notes.append("未采样形态：" + "、".join(missing))
    if audit["未指定作用域"]:
        notes.append("部分形态无作用域，无法判定其动作意图")
    samples = [r["试笔"] for r in rows]

    def maximum(section, key, names):
        values = {}
        for label in names:
            readings = [s[section][label][key] for s in samples]
            # Missing views are never filled with zero or dropped from the denominator.
            values[label] = None if None in readings else np.max(np.abs(readings), axis=0).tolist()
        return values

    return dict(
        部件=name,
        回位=True,
        复测档数=len(rows),
        重放笔=pair.pen,
        静止指纹=addresses,
        误带=leaks,
        未过=failed,
        分档=rows,
        未覆盖=notes,
        最大控点误差mm=max(s["控点误差mm"] for s in samples),
        静区峰移mm=max(
            max(r["静区峰移mm"] for r in rows),
            max(s[k]["峰移mm"] for s in samples for k in ("有笔静区", "无笔静区")),
        ),
        保护峰移mm=max(s["保护"]["峰移mm"] for s in samples),
        笔外峰移mm=max(s["笔外"]["峰移mm"] for s in samples),
        最高折角差度=max((s["形变"]["折角差度"] for s in samples if "形变" in s), default=None),
        目检=[r["名称"] for r in rows if r["试笔"].get("形变", {}).get("增角度", 0) > 3],
        重叠档数=sum(s["重叠点"] > 0 for s in samples),
        量尺数=len(pair.gauges),
        视窗数=len(windows),
        最大长宽变化mm=maximum("量尺", "长宽差mm", pair.gauges),
        最大可见宽高变化mm=maximum("视窗", "可见宽高差mm", samples[0]["视窗"]),
        范围="同档叠加静止材料位移，整件旋转随轴。静区和笔迹容差 0.001 mm，保护和笔外要求不动。仅离散采样。",
        **audit,
    )
