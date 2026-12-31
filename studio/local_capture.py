"""Isolated Blender A/B capture. No sculpting, external script evaluation or file writes to the scene."""

from contextlib import contextmanager
import numpy as np
from figure_io import keys, label, number, save
from morpheion_agentkit.core import check
from morpheion_agentkit.live import array
from morpheion_agentkit.local_guard import world_corners
from storage import sha


def topology(mesh):
    return array(mesh.loops, "vertex_index", 1, "i").ravel(), array(
        mesh.polygons, "loop_total", 1, "i"
    ).ravel()


def positions(c, obj, scale, expected, normals=None, key=None):
    ev = obj.evaluated_get(c.evaluated_depsgraph_get())
    m = ev.data
    check(
        len(m.vertices) == len(obj.data.vertices)
        and all(np.array_equal(x, y) for x, y in zip(expected, topology(m))),
        "求值点数、面序或点号变化，无法同号比较",
    )
    p = array(m.vertices, "co", 3).astype(float)
    a = np.asarray(ev.matrix_world, dtype=float)
    v = (p @ a[:3, :3].T + a[:3, 3]) * scale
    check(np.isfinite(v).all(), "非有限坐标")
    if normals is not None and key in ("a", "b"):
        normals["n" + key] = world_corners(array(m.corner_normals, "vector", 3), a)
    return v


def select(obj, region):
    mesh = obj.data
    keys(region, "点号 点属性 点组 下限")
    check(
        sum(k in region for k in ("点号", "点属性", "点组")) == 1,
        "每区给一份点号、标量点属性或点组",
    )
    t = region.get("下限", 0)
    check(number(t), "阈值须为有限数")
    if "点号" in region:
        v = region["点号"]
        check(
            "下限" not in region
            and type(v) is list
            and all(type(k) is int and 0 <= k < len(mesh.vertices) for k in v)
            and len(set(v)) == len(v),
            "点号无效或重复",
        )
        idx = np.sort(np.array(v, dtype=np.int64))
    elif "点属性" in region:
        a = mesh.attributes[region["点属性"]]
        check(
            a.domain == "POINT" and a.data_type in ("INT", "FLOAT", "BOOLEAN"), "需要点域标量"
        )
        dtype = {"INT": "i", "FLOAT": "f", "BOOLEAN": "?"}[a.data_type]
        values = array(a.data, "value", 1, dtype).ravel()
        check(np.isfinite(values).all(), "点属性不是有限数")
        idx = np.flatnonzero(values > t)
    else:
        group = obj.vertex_groups[region["点组"]]
        idx = np.array(
            [
                p.index
                for p in mesh.vertices
                if any(w.group == group.index and w.weight > t for w in p.groups)
            ],
            dtype=np.int64,
        )
    check(len(idx) > 0, "选区为空")
    return idx


def controls(c, items):
    check(type(items) is list and items, "至少给一项控制")
    result = []
    names = set()
    for s in items:
        keys(s, "对象 属性 修改器 前 后 层")
        obj = c.scene.objects[s["对象"]]
        check(obj.name in c.view_layer.objects, "控制对象不在视图层")
        check(("属性" in s) != ("修改器" in s), "每项控制指定属性或修改器之一")
        mod = "修改器" in s
        key = label(s["修改器" if mod else "属性"])
        handle = (obj.name, mod, key)
        check(handle not in names, "控制重复")
        names.add(handle)
        check(
            number(s["前"]) and number(s["后"]) and s["前"] != s["后"], "需要不同的有限前后值"
        )
        if mod:
            check({s["前"], s["后"]} == {0, 1}, "修改器开关只支持 0 和 1")
            original = int(obj.modifiers[key].show_viewport)
        else:
            check(key in obj and type(obj[key]) is float, "控制需为已有的浮点自定义属性")
            original = obj[key]
        result.append((obj, key, mod, [float(s["前"]), float(s["后"]), original]))
    return result


def change(c, props, indices):
    for (obj, k, mod, values), i in zip(props, indices, strict=True):
        if mod:
            obj.modifiers[k].show_viewport = bool(values[i])
        else:
            obj[k] = values[i]
        obj.update_tag()
    c.view_layer.update()
    dg = c.evaluated_depsgraph_get()
    for (obj, k, mod, values), i in zip(props, indices, strict=True):
        for src in (obj, obj.evaluated_get(dg)):
            actual = src.modifiers[k].show_viewport if mod else src[k]
            check(
                actual == values[i] if src == obj else abs(actual - values[i]) < 1.0e-6,
                "实际控制值不符 " + k,
            )


@contextmanager
def pose(c, items):
    """Explicit rest-relative rotations in armature space, applied only in this subprocess."""
    from mathutils import Vector, Quaternion

    keep = {}
    bones = []
    try:
        for s in items:
            keys(s, "对象 骨 轴 角度")
            obj = c.scene.objects[s["对象"]]
            check(obj.type == "ARMATURE" and obj.name in c.view_layer.objects, "姿态骨架不可用")
            p = obj.pose.bones[s["骨"]]
            check(
                p.rotation_mode == "QUATERNION" and all(p != e[0] for e in bones),
                "姿态只支持不重复的四元数骨",
            )
            axis = s["轴"]
            check(
                type(axis) is list
                and len(axis) == 3
                and all(map(number, axis))
                and np.linalg.norm(axis) > 1.0e-6
                and number(s["角度"]),
                "姿态轴或角度有误",
            )
            if obj not in keep:
                ad = obj.animation_data
                keep[obj] = (
                    (ad.action, getattr(ad, "action_slot", None)) if ad else (None, None)
                )
                if ad and ad.action:
                    ad.action = None
            q = Quaternion(
                p.bone.matrix_local.to_3x3().transposed() @ Vector(axis), np.radians(s["角度"])
            )
            bones.append((p, p.rotation_quaternion.copy(), q))
            p.rotation_quaternion = q
        if bones:
            c.view_layer.update()
            check(
                all(
                    abs(target.dot(p.rotation_quaternion)) > 0.999999 for p, _, target in bones
                ),
                "姿态写入被覆盖",
            )
        yield
    finally:
        for p, q, _ in bones:
            p.rotation_quaternion = q
        for obj, (action, slot) in keep.items():
            if action:
                obj.animation_data.action = action
                if slot:
                    obj.animation_data.action_slot = slot
        if keep:
            c.view_layer.update()


def error(a, b):
    return float(np.max(np.linalg.norm(a - b, axis=1)))


def capture(cfg, c, obj, scale, work, info, frame):
    keys(cfg, "装配 装配摘要 场景 网格 名称 目标 保护 邻环 控制 帧 阈值")
    from local_compare import layers

    label(cfg["名称"])
    groups = layers(cfg["控制"])
    states = {"a": [0] * len(cfg["控制"]), "b": [1] * len(cfg["控制"])}
    if groups:
        for name, group in zip(("x", "y"), groups):
            states[name] = [int(s["层"] == group) for s in cfg["控制"]]
    targets = select(obj, cfg["目标"])
    fixed = select(obj, cfg["保护"]) if "保护" in cfg else np.empty(0, int)
    check(not np.intersect1d(targets, fixed).size, "目标与显式保护重叠")
    topo = topology(obj.data)
    path = work / "topology.npz"
    np.savez(path, loops=topo[0], sizes=topo[1], target=targets, locked=fixed)
    steps = cfg["帧"]
    check(type(steps) is list and steps, "空帧列表")
    records = []
    labels = set()
    for i, step in enumerate(steps):
        if isinstance(step, dict):
            keys(step, "时刻 名称 姿态")
            title, t, poses = label(step["名称"]), step["时刻"], step["姿态"]
            check(type(poses) is list and poses, "附加姿态必须包含显式骨旋转")
        else:
            t, poses = step, []
            check(number(t), "无效时刻")
            title = f"帧 {t:g}"
        check(title not in labels, "姿势名称重复")
        labels.add(title)
        frame(c, t)
        initial = positions(c, obj, scale, topo)
        with pose(c, poses):
            props = controls(c, cfg["控制"])
            source = positions(c, obj, scale, topo) if poses else initial
            samples = {}
            try:
                for name, indices in states.items():
                    change(c, props, indices)
                    samples[name] = positions(c, obj, scale, topo, samples, name)
            finally:
                change(c, props, [2] * len(props))
            restored = positions(c, obj, scale, topo)
            delta = error(source, restored)
            original = [v[2] for _, _, _, v in props]
        if poses:
            frame(c, t)
            delta = max(delta, error(initial, positions(c, obj, scale, topo)))
        check(delta <= 0.0005, "内存复原误差过大 " + title)
        out = work / f"t{i:04d}.npz"
        np.savez(out, **samples)
        records.append(
            dict(
                时刻=t,
                名称=title,
                姿态=poses,
                数据=out.name,
                摘要=sha(out),
                复原误差=delta,
                原始值=original,
            )
        )
    note = dict(
        名称=cfg["名称"],
        拓扑=path.name,
        拓扑摘要=sha(path),
        邻环=cfg.get("邻环", 2),
        阈值=cfg.get("阈值", {}),
        帧=records,
        来源=dict(
            装配摘要=info["装配摘要"],
            配方摘要=info["配方摘要"],
            网格=obj.name,
            控制=cfg["控制"],
            目标=cfg["目标"],
            保护=cfg.get("保护"),
        ),
    )
    if groups:
        note["来源"]["修改器顺序"] = [dict(名称=m.name, 类型=m.type) for m in obj.modifiers]
        info["分层"] = groups
    save(work / "recipe.json", note)
    info.update(
        姿势数=len(records),
        点数=len(obj.data.vertices),
        目标点数=len(targets),
        保护点数=len(fixed),
        复原最大误差=max(z["复原误差"] for z in records),
    )
