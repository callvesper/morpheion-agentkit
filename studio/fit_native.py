"""Isolated Blender side of preview --fit. All controls and shape keys are temporary."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy
import numpy as np

from figure_capture import frame
from figure_io import read, save
from fit_gauges import gauges, judge, readings
from morpheion_agentkit.core import check
from morpheion_agentkit.live import array
from morpheion_agentkit.local_guard import Protection
from morpheion_agentkit.proxy_fit import solve
from local_capture import change, controls, error, pose, positions, select, topology
from local_compare import layers
from storage import atomic, digest, sha


def save_copy(file):
    check(not file.exists(), "工程副本已存在")
    check(
        bpy.ops.wm.save_as_mainfile(filepath=str(file), copy=True, relative_remap=True) == {"FINISHED"},
        "工程另存失败",
    )


def sample(work):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    c = bpy.context
    mesh = bpy.data.meshes.new("Grid")
    obj = bpy.data.objects.new("Pad", mesh)
    c.scene.collection.objects.link(obj)
    v = [(i * 0.003, j * 0.003, 0) for j in range(-8, 9) for i in range(-8, 9)]
    f = [[i, i + 1, i + 18, i + 17] for i in range(len(v) - 17) if i % 17 != 16]
    mesh.from_pydata(v, [], f)
    mesh.update()
    active = [i for i, (x, y, z) in enumerate(v) if max(abs(x), abs(y)) < 0.018]
    obj.vertex_groups.new(name="Patch").add(active, 1.0, "REPLACE")
    obj.shape_key_add(name="Basis")
    control = []
    for name, z in [("A", 0.0002), ("B", 0.0003)]:
        key = obj.shape_key_add(name=name, from_mix=False)
        key.data[144].co.z = z
        obj[name] = 0.0
        dr = key.driver_add("value").driver
        dr.type = "AVERAGE"
        var = dr.variables.new()
        var.type = "SINGLE_PROP"
        var.targets[0].id = obj
        var.targets[0].data_path = '["' + name + '"]'
        control.append({"对象": "Pad", "属性": name, "层": name, "前": 0.0, "后": 1.0})
    for t, angle in [(1, 0), (4, 20)]:
        obj.rotation_euler.x = np.radians(angle)
        obj.keyframe_insert("rotation_euler", frame=t)
    c.scene.frame_set(1)
    save_copy(work / "pad.blend")
    steps = [
        {
            "时刻": t,
            "测站": [{"点号": [138, 144, 150], "方向": [0, 0, 1], "范围mm": [1.36, 1.55]}],
            "反例": [
                {"点号": [138, 144, 150], "方向": [0, 1, 0], "范围mm": [-0.6, 0.6]},
                {"点号": [138, 142, 150], "方向": [0, 0, 1], "范围mm": [-0.05, 1.25]},
            ],
        }
        for t in [1, 2.5, 4]
    ]
    area = {
        "名称": "crown",
        "结构": "中央隆起，保护边缘和侧向走向",
        "目标": {"点组": "Patch"},
        "保护": {"点号": [0, 16, 272, 288]},
        "控制": control,
        "锚点": [[144, 0, 0, 1.5]],
        "粗化": "auto",
        "误差预算mm": 0.01,
        "限移mm": 1.7,
        "强度": [0.5, 1.0, 1.25],
        "帧": steps,
    }
    save(work / "job.json", {"装配": "pad.blend", "网格": "Pad", "区域": [area]})


def open_mesh(file, spec):
    check(
        bpy.ops.wm.open_mainfile(filepath=str(file), load_ui=False, use_scripts=False) == {"FINISHED"},
        "打开失败",
    )
    c = bpy.context
    if "场景" in spec:
        c.window.scene = bpy.data.scenes[spec["场景"]]
    obj = c.scene.objects[spec["网格"]]
    check(
        obj.type == "MESH" and obj.name in c.view_layer.objects and obj.data.users == 1,
        "要求视图层内的单用户网格",
    )
    check(
        not obj.library and not obj.data.library and not obj.show_only_shape_key,
        "请给本地网格并关闭独显形态键",
    )
    check(not obj.data.shape_keys or obj.data.shape_keys.use_relative, "需要相对形态键")
    return c, obj, 1000 * c.scene.unit_settings.scale_length, topology(obj.data)


def attribute(c, items, get, specs):
    if items is None:
        return {}
    props = controls(c, items)
    groups = layers(items)
    choices = {"前": [0] * len(items), "后": [1] * len(items)}
    for i, group in enumerate(groups):
        choices["层" + str(i + 1)] = [int(s["层"] == group) for s in items]
    state = {}
    base = get()
    try:
        for title, bits in choices.items():
            change(c, props, bits)
            state[title] = readings(get(), specs)
    finally:
        change(c, props, [2] * len(items))
    check(error(base, get()) <= 0.0005, "归因后未复原")

    def diff(a, b):
        return [x["读数mm"] - y["读数mm"] for x, y in zip(state[a]["测站"], state[b]["测站"])]

    result = {"分层": groups, "实测": state, "合计mm": diff("后", "前")}
    if groups:
        result.update(
            层1mm=diff("层1", "前"),
            层2mm=diff("层2", "前"),
            联动mm=(np.array(diff("后", "层1")) - diff("层2", "前")).tolist(),
        )
    return result


def install(obj, offset, scale, proxy):
    if not obj.data.shape_keys:
        obj.shape_key_add(name="Basis", from_mix=False)
    sk = obj.data.shape_keys
    key = obj.shape_key_add(name="morpheion-agentkit.Local", from_mix=False)
    key.relative_key = sk.reference_key
    original = array(sk.reference_key.data, "co", 3)
    key.data.foreach_set("co", (original + offset / scale).astype("f").ravel())
    key.slider_max = 2.0
    key.value = 0.0
    obj.data.update()
    bpy.context.view_layer.update()
    if "误差预算mm" in proxy:
        stored = array(key.data, "co", 3).astype(float)
        difference = (stored - original) * scale - offset
        rounding = float(np.linalg.norm(difference, axis=1).max()) * proxy["最大强度"]
        total = proxy["原网误差上界mm"] + rounding
        check(total <= proxy["误差预算mm"], "形态键写入精度不足，无法满足误差预算")
        proxy.update(写键误差mm=rounding, 含写键误差上界mm=total)
    return key


def set_strength(c, key, value):
    key.value = value
    c.view_layer.update()
    check(abs(key.value - value) < 1e-6, "试修强度被覆盖")


def signature(points):
    import hashlib

    return hashlib.sha256(points.tobytes()).hexdigest()


def crossings(mesh, points, guard):
    # Keep the original identities of the polygons even if Blender flips a quad diagonal.
    from morpheion_agentkit.continuity import intersection_segment
    from morpheion_agentkit.live import tree

    c, obj, _, _ = mesh
    m = obj.evaluated_get(c.evaluated_depsgraph_get()).data
    faces = array(m.loop_triangles, "vertices", 3, "i")
    poly = array(m.loop_triangles, "polygon_index", 1, "i").ravel()
    near = np.flatnonzero((guard.distance[faces] <= guard.rings).any(axis=1))
    local = tree({"v": points, "f": faces[near]})
    full = tree({"v": points, "f": faces})
    hits = set()
    for x, j in local.overlap(full):
        i = near[x]
        if poly[i] == poly[j] or len(set(faces[i]).intersection(faces[j])) >= 2:
            continue
        if intersection_segment(points[faces[i]], points[faces[j]]) is not None:
            hits.add(tuple(sorted((int(poly[i]), int(poly[j])))))
    return hits


def evaluate(mesh, area, step, guard, key, views=None, replay=None):
    c, obj, scale, topo = mesh

    def get():
        return positions(c, obj, scale, topo)

    specs = gauges(step, guard)
    frame(c, step["时刻"])
    initial = get()
    with pose(c, step.get("姿态", [])):
        a = get()
        if replay is None:
            attribution = attribute(c, area.get("控制"), get, specs)
            prior = crossings(mesh, a, guard)
        else:
            check(views is not None and signature(a) == replay["原摘要"], "补图原件坐标不符，请重算")
        trials = []
        try:
            for index, value in enumerate(area["强度"]):
                set_strength(c, key, value)
                b = get()
                if views is not None:
                    from fit_review import drawing

                    views.append(drawing(guard, a, b, specs))
                if replay is not None:
                    check(signature(b) == replay["试修"][index]["坐标摘要"], "补图试修坐标不符，请重算")
                    continue
                result = judge(guard, a, b, specs, area["限移mm"])
                hits = crossings(mesh, b, guard)
                added = hits - prior
                if added:
                    result["拦截"].append("新增自交")
                trials.append(
                    dict(
                        **result,
                        强度=value,
                        坐标摘要=signature(b),
                        自交={
                            "原有": len(prior),
                            "当前": len(hits),
                            "新增": len(added),
                            "新增面号": sorted(added)[:10],
                        },
                    )
                )
        finally:
            set_strength(c, key, 0.0)
        restore = error(a, get())
    restore = max(restore, error(initial, get()))
    check(restore <= 0.0005, "姿势或试修撤回失败")
    if replay is not None:
        return replay
    return {
        "时刻": step["时刻"],
        "原件": readings(a, specs),
        "原摘要": signature(a),
        "归因": attribution,
        "最小响应": guard.rules["最小响应"],
        "试修": trials,
        "撤回误差mm": restore,
    }


def check_states(mesh, area, rows, key=None, chosen=None):
    c, obj, scale, topo = mesh

    def get():
        return positions(c, obj, scale, topo)

    for step, row in zip(area["帧"], rows, strict=True):
        frame(c, step["时刻"])
        with pose(c, step.get("姿态", [])):
            if key is not None:
                check(abs(key.value - chosen) < 1e-6, "冷开强度不符")
                idx = area["强度"].index(chosen)
                check(signature(get()) == row["试修"][idx]["坐标摘要"], "冷开试修坐标不符")
                set_strength(c, key, 0.0)
            check(signature(get()) == row["原摘要"], "原件与零强度坐标不符")
            if key is not None:
                set_strength(c, key, chosen)


def run_area(task, area, work, index):
    from fit_cli import decision_data, fingerprints, view_source
    from fit_gauges import select as choose

    source = Path(task["source"])
    out = Path(task["cache"])
    spec = task["job"]
    # Pose and region dependencies are independent. Every dependency participates in the key.
    ids = fingerprints(task["stamp"], area)
    issued = {}
    views = {}
    rows = [task["prior"].get(k) for k in ids]
    draw = set(task["views"]).intersection(ids)
    missing = [i for i, k in enumerate(ids) if k not in task["prior"] or k in draw]
    mesh = None
    if missing or task["project"]:
        mesh = open_mesh(source, spec)
        check(sha(source) == task["model_hash"], "装配载入时发生变化")
        c, obj, scale, topo = mesh
        active = select(obj, area["目标"])
        locked = select(obj, area["保护"]) if "保护" in area else ()
        g = Protection(
            len(obj.data.vertices), *topo, active, locked, area.get("邻环", 2), area.get("阈值")
        )
        delta, proxy = solve(
            array(obj.data.vertices, "co", 3) * scale,
            g,
            area["锚点"],
            area.get("粗化", "auto"),
            budget_mm=area.get("误差预算mm"),
            max_strength=max(area["强度"]),
        )
        t = c.scene.frame_current_final
        # Compare the unmodified evaluation against the zeroed new key, even for existing keys.
        original = []
        for i in missing:
            step = area["帧"][i]
            frame(c, step["时刻"])
            with pose(c, step.get("姿态", [])):
                original.append(signature(positions(c, obj, scale, topo)))
        key = install(obj, delta, scale, proxy)
        for i, mark in zip(missing, original, strict=True):
            token = ids[i]
            pictures = [] if token in draw else None
            row = evaluate(mesh, area, area["帧"][i], g, key, pictures, rows[i])
            check(row["原摘要"] == mark, "加键改变了原件")
            if token not in task["prior"]:
                row.update(代理=proxy, 指纹=token)
                rows[i] = decision_data(row) if task["project"] else None
                issued[token] = digest(row)
                atomic(out / (token + ".json"), {"row": row, "sha256": issued[token]})
            if pictures is not None:
                item = {"指纹": token, "来源": view_source(row), "视图": pictures}
                views[token] = digest(item)
                atomic(out.parent / "views" / (token + ".json"), {"row": item, "sha256": views[token]})
    summary = {"issued": issued, "views": views}
    if not task["project"]:
        return summary
    chosen = choose(rows, area["强度"], area.get("最小改善mm", 0.001))["选用"]
    if chosen is not None:
        summary.update(选用=chosen, 帧指纹=ids)
        frame(c, t)
        set_strength(c, key, chosen)
        summary.update(键名=key.name, 文件=f"area-{index}.blend")
        save_copy(work / summary["文件"])
        summary["文件摘要"] = sha(work / summary["文件"])
    return summary


def run(work, mode, task=None):
    if mode == "sample":
        sample(work)
        return
    if task is None:
        task = read(work / "task.json")
    if mode == "compute":
        from fit_cli import directory_lock

        with directory_lock(Path(task["cache"])):
            check(work.is_dir(), "试修目录已撤回")
            result = [run_area(task, a, work, i) for i, a in enumerate(task["job"]["区域"])]
        save(work / "summary.json", result)
        save(work / "computed.json", {"pid": os.getpid()})
    else:
        records = read(work / "verify.json")

        results = read(work / "summary.json")
        for area, record in zip(task["job"]["区域"], results, strict=True):
            if "文件" not in record:
                continue
            mesh = open_mesh(work / record["文件"], task["job"])
            key = mesh[1].data.shape_keys.key_blocks[record["键名"]]
            rows = [records[k] for k in record["帧指纹"]]
            check_states(mesh, area, rows, key, record["选用"])
        save(work / "cold.json", {"已复核": True, "pid": os.getpid()})


if __name__ == "__main__":
    run(Path(sys.argv[-2]), sys.argv[-1])
