"""Pair actual Blender armature-plus-morph readback with material transfer."""

import hashlib
import bpy
import numpy as np

from morpheion_agentkit import actuator, armature, follow_mesh
from morpheion_agentkit.core import check
from morpheion_agentkit.density import compare_facets
from morpheion_agentkit.live import Frame, tree, array, self_hits, bounds, pair_count
from morpheion_agentkit.pose import plan, projected
from morpheion_agentkit.quad_audit import QuadAudit
from morpheion_agentkit.skinfield import Binding
from morpheion_agentkit.stencil import Transfer
from loft_payload import restore
from loft_studio import separate, snapshot, evaluate
from topology_studio import read_normals


def inspect(c, parts, role, audit, expected):
    frame = Frame(c)
    trees = {}
    boxes = {}
    hits = {}
    cross = []
    keys = {}
    peak = 0.0
    for name, ob in parts.items():
        geo = frame.surface(ob.name)
        p, f = geo["v"], geo["f"]
        check(p.shape == expected[name].shape, "实际骨架点数不符")
        error = float(np.linalg.norm(p - expected[name], axis=1).max())
        check(np.isfinite(error), "骨架非有限求值")
        peak = max(peak, error)
        if name == role:
            actual = frame.evaluated(ob.name).data
            owner = array(actual.loop_triangles, "polygon_index", 1, "i").ravel()
            out = audit.read(p, f, owner)
            normals = array(actual.vertices, "normal", 3)
            sample = dict(p=p, f=f, n=normals)
        tree1 = tree(geo)
        count = self_hits(geo, tree1)
        if count:
            hits[name] = count
        low, high = bounds(p, 0)
        for other, (a, b) in boxes.items():
            if (low > b).any() or (high < a).any():
                continue
            pairs = pair_count(trees[other], tree1)
            if pairs:
                cross.append([other, name, pairs])
        trees[name] = tree1
        boxes[name] = (low, high)
        dig = hashlib.sha256(np.ascontiguousarray(p))
        dig.update(np.ascontiguousarray(f))
        keys[name] = dig.hexdigest()
    return dict(
        求值峰差mm=peak,
        自交=hits,
        交叉=cross,
        求值摘要=keys,
        面角={
            k: out[k]
            for k in ("四边面数", "局部非凸面数", "非凸面号", "反向三角面数", "全部退化三角数", "换对角数")
        },
    ), sample


def sample(c, group, rig, doc, ctrl, binding, original, settings, compare, path, follow):
    centers, edits, _ = settings
    part = binding.name
    obj = group.parts[part]
    audit = QuadAudit.from_mesh(obj.data, [])
    expected_groups = armature.read(obj, binding)
    expected_groups.update(armature.rest_check(rig, binding, group.unit))
    saved = []
    rows = []
    try:
        for i, (label, ref, rot, train) in enumerate(binding.poses):
            values, angles = binding.cases[ref]
            actuator.apply(c, group.parts, ctrl["主件"], edits, centers, values, angles)
            matrices = armature.set_pose(c, rig, binding, rot, group.unit)
            baseline = projected(original, centers, edits, values, angles)
            baseline = binding.assembly(baseline, rot)
            if follow:
                baseline[part] = path.apply(baseline[part][: path.n])
            detail, data = inspect(c, group.parts, part, audit, baseline)
            if compare is None:
                saved.append(data)
            else:
                first, source = compare[i]
                check(
                    first["名称"] == label
                    and all(first["求值摘要"][k] == v for k, v in detail["求值摘要"].items() if k != part),
                    "权重迁移影响了其他部件",
                )
                expected = path.apply(source["p"])
                gap = np.linalg.norm(expected - data["p"], axis=1)
                stable = ~path.movable()
                err = gap[: path.n][stable]
                tip = int(gap.argmax())
                check(len(first["面角"]["非凸面号"]) == first["面角"]["局部非凸面数"], "原网非凸面记录不全")
                detail.update(
                    映射峰差mm=float(gap[tip]),
                    映射峰点=tip,
                    峰点来源=path.describe(tip),
                    保留点峰差mm=float(err.max(initial=0.0)),
                    **compare_facets(source["p"], source["f"], data["p"], data["f"]),
                    **read_normals(source["n"], data["n"], path),
                )
            rows.append(dict(名称=label, 动作=ref, 校准=train, **matrices, **detail))
        return dict(**expected_groups, 分档=rows), list(zip(rows, saved))
    finally:
        armature.set_pose(c, rig, binding, {}, group.unit)
        actuator.reset(c, group.parts, ctrl["主件"], edits, centers)


def confirm(c, packet, options, progress):
    check(
        set(packet) == {"原", "新", "原控", "新控", "原权", "新权", "映射"}
        and type(options) is dict
        and set(options) <= {"随面"}
        and type(options.get("随面", False)) is bool,
        "骨权回装参数无效",
    )
    path = Transfer.from_data(restore(packet["映射"]))
    peek = snapshot(c)
    count = len(bpy.data.armatures)
    nodes = len(bpy.data.node_groups)
    baseline = None
    result = {}
    try:
        for title in ("原", "新"):
            doc, program, rigdata = (restore(packet[title + suffix]) for suffix in ("", "控", "权"))
            binding = Binding(doc, program, rigdata)
            check(binding.count == (path.n if title == "原" else path.count), "骨权与布线映射点数不同")
            if title == "原":
                shared = {k: v for k, v in rigdata.items() if k not in ("来源", "权重")}
            else:
                check(
                    shared == {k: v for k, v in rigdata.items() if k not in ("来源", "权重")},
                    "动作或骨架发生变化",
                )
            settings = plan(doc, program)
            progress("骨架实测", title, len(binding.poses), "档")
            with separate(c, doc) as group:
                neutral = evaluate(c, group)
                check(
                    not neutral["提示"] and all(not q["求值边界边数"] for q in neutral["部件"].values()),
                    "骨架需要闭合的无异常试样",
                )
                original = {
                    name: array(ob.data.vertices, "co", 3).astype(float) * group.unit
                    for name, ob in group.parts.items()
                }
                actuator.install(group, program, *settings[:2])
                with armature.mount(c, group, binding) as rig:
                    follow = options.get("随面", False) and title == "新"
                    with follow_mesh.attach(
                        c, group.parts[binding.name], path if follow else None
                    ) as graph:
                        report, saved = sample(
                            c, group, rig, doc, program, binding, original, settings, baseline, path, follow
                        )
                        if follow:
                            report["随面"] = {k: graph[k] for k in ("原点数", "新增点数", "最大来源数")}
                result[title] = report
                if title == "原":
                    baseline = saved
    finally:
        check(
            peek == snapshot(c) and count == len(bpy.data.armatures) and nodes == len(bpy.data.node_groups),
            "骨架场景未复原",
        )
    return dict(回位=True, **result)
