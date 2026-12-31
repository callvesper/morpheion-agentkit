"""Assemble and inspect exactly the requested material gauges and pose samples."""

from contextlib import ExitStack
import bpy
import numpy as np

from morpheion_agentkit import actuator, armature, follow_mesh
from morpheion_agentkit.core import check
from morpheion_agentkit.live import Frame, array, bounds, tree
from morpheion_agentkit.measures import Landmarks, validate
from morpheion_agentkit.pose import plan, projected, stamp
from morpheion_agentkit.quad_audit import QuadAudit
from morpheion_agentkit.recall_pose import signatures
from morpheion_agentkit.skinfield import Binding
from morpheion_agentkit.stencil import Transfer
from loft_payload import restore
from loft_studio import separate, snapshot


def intersections(parts, trees, a, b):
    """Bounded face witnesses from Blender's evaluated triangles, with parent polygon numbers."""

    def site(key, index):
        item = parts[key]
        tri = item["f"][index]
        face = int(item["owner"][index])
        return dict(
            面=face,
            三角=int(index),
            点=tri.tolist(),
            面组=[k for lo, hi, k, _ in item["groups"] if lo <= face < hi],
            三角中心mm=item["v"][tri].mean(0).round(5).tolist(),
        )

    f = parts[a]["f"]
    pairs = trees[a].overlap(trees[b])
    count = 0
    first = []
    for i, j in pairs:
        if a == b and (j <= i or not set(f[i]).isdisjoint(f[j])):
            continue
        count += 1
        if len(first) < 12:
            first.append([site(a, i), site(b, j)])
    return count, first


def windows(request, names, titles):
    from morpheion_agentkit.sight import series

    if "视窗" not in request:
        return {}
    specs = request["视窗"]
    check(
        type(specs) is list
        and all(type(r) is dict and r.get("期望", "可见") in ("可见", "遮挡") for r in specs),
        "视窗期望填可见或遮挡",
    )
    rows = series([{k: v for k, v in r.items() if k != "期望"} for r in specs], names, titles)
    return {
        k: (v, {r["名称"]: r["期望"] for r in specs if "期望" in r and k in r.get("姿势", titles)})
        for k, v in rows.items()
    }


def reading(c, group, labels, audits, expected, sight=None, measured=None):
    import hashlib

    frame = Frame(c)
    parts, sign, trees, boxes = {}, {}, {}, {}
    warnings = []
    peak = 0.0
    for name, ob in group.parts.items():
        geo = frame.surface(ob.name)
        p, f = geo["v"], geo["f"]
        check(p.shape == expected[name].shape, "实测点序不符")
        peak = max(peak, float(np.max(np.linalg.norm(p - expected[name], axis=1))))
        data = frame.evaluated(ob.name).data
        owner = array(data.loop_triangles, "polygon_index", 1, "i").ravel()
        check(len(data.polygons) == len(ob.data.polygons), "修改器改变了面组")
        parts[name] = dict(v=p, f=f, groups=labels[name], owner=owner)
        key = hashlib.sha256(np.ascontiguousarray(p))
        key.update(np.ascontiguousarray(f))
        sign[name] = key.hexdigest()
        checkup = audits[name].read(p, f, owner)
        for k in ("全部退化三角数", "反向三角面数", "局部非凸面数"):
            if checkup[k]:
                warnings.append(
                    dict(
                        项目=k,
                        部件=name,
                        数量=checkup[k],
                        定位=checkup["退化面号"][:12] if k == "全部退化三角数" else checkup["重点"][:12],
                    )
                )
        trees[name] = tree(geo)
        hits, pairs = intersections(parts, trees, name, name)
        if hits:
            warnings.append(dict(项目="自交", 部件=name, 数量=hits, 定位=pairs))
        low, high = bounds(p, 0)
        for other, (a, b) in boxes.items():
            if (low > b).any() or (high < a).any():
                continue
            cross, pairs = intersections(parts, trees, other, name)
            if cross:
                warnings.append(dict(项目="部件交叉", 部件=[other, name], 数量=cross, 定位=pairs))
        boxes[name] = (low, high)
    if sight is not None:
        from morpheion_agentkit.sight import inspect

        views, required = sight
        rows = inspect(views, boxes, trees)
        for key, row in rows.items():
            status = row["状态"]
            if status not in ("可见", "遮挡") or status != required.get(key, status) or row["边界截到目标"]:
                warnings.append(
                    dict(
                        项目="视窗",
                        名称=key,
                        状态=status,
                        边界截到目标=row["边界截到目标"],
                        可见采样数=row["可见"],
                        期望=required.get(key),
                    )
                )
        if measured is not None:
            measured["视窗"] = rows
    if peak >= 0.001:
        warnings.append(dict(项目="求值峰差mm", 实测=peak))
    return parts, sign, warnings, peak


def confirm(c, packet, options, progress):
    check(
        type(packet) is dict
        and set(packet) == {"配方", "控制", "绑定", "映射", "标尺"}
        and type(options) is dict
        and set(options) == {"明细"}
        and type(options["明细"]) is bool,
        "量体输入字段不符",
    )
    doc, ctrl, raw, mapping, request = [
        restore(packet[k]) for k in ("配方", "控制", "绑定", "映射", "标尺")
    ]
    check(raw is None or ctrl is not None, "量体绑定需要控制")
    check(mapping is None or raw is not None, "随面映射需要绑定")
    bind = Binding(doc, ctrl, raw) if raw is not None else None
    path = Transfer.from_data(mapping) if mapping is not None else None
    if path is not None:
        follow_mesh.supports(path)
    centers, edits, cases = plan(doc, ctrl) if ctrl is not None else ({}, None, [("静止", {}, {})])
    poses = {k: (k, w, r, {}) for k, w, r in cases}
    if bind is not None:
        poses = {k: (ref, *bind.cases[ref], rotation) for k, ref, rotation, _ in bind.poses}
    choices = validate(request, stamp(doc), poses)
    # Establish the rest ledger first even if the selected poses omit it.
    names = {spec["名称"]: spec.get("面组", []) for spec in doc["部件"]}
    checks = windows(request, names, choices)
    result = []
    rejected = []
    init = (snapshot(c), len(bpy.data.armatures), len(bpy.data.node_groups))
    try:
        with separate(c, doc) as group, ExitStack() as stack:
            check(
                not group.details and not any(ob.modifiers for ob in group.parts.values()),
                "量体使用无装饰直建部件",
            )
            original = {
                k: array(o.data.vertices, "co", 3).astype(float) * group.unit
                for k, o in group.parts.items()
            }
            audits = {k: QuadAudit.from_mesh(o.data, []) for k, o in group.parts.items()}
            if ctrl is not None:
                actuator.install(group, ctrl, centers, edits)
            if bind is not None:
                rig = stack.enter_context(armature.mount(c, group, bind))
                armature.read(group.parts[bind.name], bind)
                stack.enter_context(follow_mesh.attach(c, group.parts[bind.name], path))
            c.view_layer.update()
            neutral = signatures(c, group.parts)
            for k, o in group.parts.items():
                actual = o.evaluated_get(c.evaluated_depsgraph_get()).data
                audits[k].read(
                    Frame(c).surface(o.name)["v"],
                    array(actual.loop_triangles, "vertices", 3, "i"),
                    array(actual.loop_triangles, "polygon_index", 1, "i").ravel(),
                )
            try:
                for title in choices:
                    progress("量体", title)
                    ref, values, turns, rot = poses[title]
                    expected = original
                    if ctrl is not None:
                        actuator.apply(c, group.parts, ctrl["主件"], edits, centers, values, turns)
                        expected = projected(original, centers, edits, values, turns)
                    if bind is not None:
                        armature.set_pose(c, rig, bind, rot, group.unit)
                        expected = bind.assembly(expected, rot)
                        if path is not None:
                            expected[bind.name] = path.apply(expected[bind.name][: path.n])
                    sight = {}
                    parts, sign, warnings, peak = reading(
                        c, group, names, audits, expected, checks.get(title), sight
                    )
                    gauges, problems = Landmarks(request, parts).read(options["明细"])
                    result.append(
                        dict(名称=title, 动作=ref, 求值摘要=sign, 求值峰差mm=peak, **gauges, **sight)
                    )
                    if problems or warnings:
                        rejected.append(dict(名称=title, 原因=warnings + problems))
                    del parts
            finally:
                if bind is not None:
                    armature.set_pose(c, rig, bind, {}, group.unit)
                if ctrl is not None:
                    actuator.reset(c, group.parts, ctrl["主件"], edits, centers)
                check(neutral == signatures(c, group.parts), "量体没有复位")
    finally:
        check(init == (snapshot(c), len(bpy.data.armatures), len(bpy.data.node_groups)), "量体场景未复原")
    return dict(分档=result, 未过=rejected, 回位=True)
