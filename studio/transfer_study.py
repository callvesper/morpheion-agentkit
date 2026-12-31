"""Read paired poses, transfer to two independent meshes and reopen the shared field."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from interpose_study import inventory, reject
from paint_study import module
from storage import canonical, digest, sha


def export(doc):
    from scene_study import export_study

    def checked(row):
        a = row["转移"]
        check(
            row["输入"] == digest(doc)
            and row["原改摆复测"]
            and row["单撤"]
            and row["试算复位"]
            and len(row["保护"]) >= 21
            and row["骨差数"] == 17
            and row["三种作用"]
            and a["时刻数"] == 37
            and a["控制点数"] == 7
            and a["轨迹节点数"] == 6
            and a["峰帧"] == 8.25
            and a["邻件相交"] == a["组内相交"] == 0
            and len(a["成员"]) == 2
            and len(a["自查"]) == 2
            and all(v["原生峰差mm"] < 0.001 and v["主伸缩上界"] < 1.47 for v in a["分件"].values()),
            "转移试件不符",
        )

    result = export_study("转移", doc, __file__, checked)
    src = Path(result["工程"]).with_name("source-panel.blend")
    check(src.is_file() and not src.is_symlink() and sha(src) == result["冷开"]["原件sha256"], "保留原片")
    return dict(result, 原片=str(src))


def shapes(c, hs, plan):
    old = c.scene.frame_current, c.scene.frame_subframe
    try:
        group = hs.objects(c, plan.targets)
        return digest([hs.geometry(hs.seek(c, t), group, 1000.0, True)[1] for t in plan.times])
    finally:
        c.scene.frame_set(old[0], subframe=old[1])


def bones(c, kit, errors):
    import numpy as np

    x = module(kit, "transfer_capture")
    rig = module(kit, "cohort_case").build(c)["摆轴"]
    a, b = (rig, "FKO_圆轴"), (rig, "FKO_标轴")
    seq = [[1, 3, 8]]
    origin = [0.0, 0.0, 0.0]
    v = [1.0, 0.0, 0.0]
    time = c.scene.frame_current_final
    errors.append(reject(lambda: x.capture(c, a, a, seq, origin, v)))
    errors.append(reject(lambda: x.capture(c, a, (rig, "漏骨"), seq, origin, v)))
    rows = x.capture(c, a, b, seq, origin, v, True)
    check(time == c.scene.frame_current_final and len(rows) == 17, "读取骨差的时刻或时钟异常")
    for t, row in zip([1.0, 2.0, 3.0], rows[::8], strict=True):
        dg = x.seek(c, t)
        first = x.matrix(*a, dg, 1000.0)
        second = x.matrix(*b, dg, 1000.0)
        p = np.array([3.0, 8.0, 5.0, 1.0])
        reference = first @ p
        result = second @ p
        target = np.asarray(row["转动"]) @ (reference[:3] - row["原中心mm"]) + row["新中心mm"]
        check(np.linalg.norm(target - result[:3]) < 1.0e-4, "骨差离轴点不匹配")
    return len(rows)


def create(c, kit, doc, model):
    import bpy

    hs = module(kit, "transfer_scene")
    case = module(kit, "transfer_case")
    hem = module(kit, "hem_scene")
    guard = []
    n = bones(c, kit, guard)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = case.build(c)
    spec = doc["配方"]
    plan = hs.Plan(spec)
    src = model.with_name("source-panel.blend")
    c.scene.frame_set(4, subframe=0.25)
    check(
        not src.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(src), copy=True, compress=True),
        "无法保留原片",
    )
    before = inventory()
    base = hem.replay(c, obj)
    mark = shapes(c, hs, plan)

    def same():
        check(
            inventory() == before
            and c.scene.frame_current_final == 4.25
            and shapes(c, hs, plan) == mark
            and hem.verify(c, obj) == base,
            "资源、原改摆、位置或时刻变化",
        )

    for mode in ["球面", "轴向"]:
        trial = hs.evaluate(c, obj, case.example(mode)["配方"], install=True)
        check(hs.replay(c, obj)["批次"] == trial["批次"], "切换作用范围失败")
        hs.revoke(c, obj)
        same()
    first = hs.evaluate(c, obj, spec)
    same()

    def invalid(raw, **opts):
        guard.append(reject(lambda: hs.evaluate(c, obj, raw, install=True, **opts)))
        same()

    invalid(dict(spec, 成员=spec["成员"][1:], 守点={}))
    invalid(dict(spec, 邻件=["丢失"]))
    invalid(dict(spec, 名称="换配方"), expected=first["批次"])
    invalid(spec, expected="过期")
    invalid(dict(spec, 限移mm=3.0))
    invalid(dict(spec, 单位帧限移mm=0.02))
    invalid(dict(spec, 守点={obj.name: [-1]}))
    invalid(dict(spec, 守点={obj.name: [666]}))
    invalid(dict(spec, 主伸缩范围=[0.99, 1.01]))
    rest = c.scene.objects["横梁"]
    rest.delta_location.z = -0.10
    invalid(spec)
    rest.delta_location.z = 0.05
    invalid(spec, expected=first["批次"])
    rest.delta_location.z = 0.0

    def interrupt(n, t):
        if n == len(plan.times) + 5:
            raise ValueError("取消")

    invalid(spec, progress=interrupt)
    invalid(spec, validator=lambda *_: False)
    result = hs.evaluate(c, obj, spec, install=True, expected=first["批次"])
    check(
        dict(first, 写入=True) == result
        and hs.replay(c, obj)["批次"] == result["批次"]
        and shapes(c, hs, plan) != mark,
        "装入核对失败",
    )
    c.scene["转移实测"] = canonical(
        dict(原片=mark, 原件sha256=sha(src), 骨差数=n, 三种作用=True, 保护=guard, 原改摆=base)
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "转移副本保存失败",
    )


def cold(c, kit, doc, model):
    hs = module(kit, "transfer_scene")
    hem = module(kit, "hem_scene")
    ob = c.scene.objects[doc["对象"]]
    tests = json.loads(c.scene["转移实测"])
    guard = tests["保护"]
    plan = hs.Plan(doc["配方"])
    stats = hs.replay(c, ob)
    other = c.scene.objects[plan.targets[-1]]
    check(hs.verify(c, other) == stats, "批次未共享")
    guard.append(reject(lambda: hs.evaluate(c, ob, doc["配方"], install=True)))
    guard.append(reject(lambda: hem.revoke(c, ob)))
    neighbor = c.scene.objects[plan.neighbours[0]]
    neighbor.delta_location.z = 0.003
    guard.append(reject(lambda: hs.replay(c, ob)))
    neighbor.delta_location.z = 0.0
    mods, g, helper, mesh, act = hs.native.inspect(hs.objects(c, plan.targets))

    def toggle(o, attr, value):
        old = getattr(o, attr)
        setattr(o, attr, value)
        guard.append(reject(lambda: hs.revoke(c, other)))
        setattr(o, attr, old)

    toggle(mods[0][1], "show_render", False)
    toggle(mods[-1][1], "show_viewport", False)
    toggle(g.nodes["叠加转移"], "mute", True)
    toggle(g.nodes["横向距离向量"], "operation", "ADD")
    toggle(g.nodes["根部保护"], "interpolation_type", "SMOOTHSTEP")
    toggle(g.nodes["原中心"].inputs["Index"], "default_value", 5)
    toggle(helper, "hide_render", False)
    toggle(act.fcurves[0], "lock", True)
    toggle(ob.data.shape_keys.key_blocks[1], "name", "手改")
    toggle(ob.modifiers[0], "show_viewport", False)
    ob.modifiers.new("上面另加", "SMOOTH")
    guard.append(reject(lambda: hs.revoke(c, other)))
    ob.modifiers.remove(ob.modifiers[-1])
    point = mesh.shape_keys.key_blocks[2].data[3]
    old = point.co.copy()
    point.co.y += 0.01
    guard.append(reject(lambda: hs.revoke(c, ob)))
    point.co = old
    check(hs.replay(c, ob) == stats and c.scene.frame_current_final == 4.25, "转移复测不符")
    result = hs.revoke(c, other)
    check(
        result["撤回件数"] == 2
        and result["撤回节点数"] == stats["轨迹节点数"]
        and shapes(c, hs, plan) == tests["原片"]
        and hem.replay(c, ob) == tests["原改摆"]
        and c.scene.frame_current_final == 4.25,
        "单撤未回到原改摆",
    )
    return dict(
        tests, 输入=digest(doc), sha256=sha(model), 转移=stats, 试算复位=True, 原改摆复测=True, 单撤=True
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(create, cold)
