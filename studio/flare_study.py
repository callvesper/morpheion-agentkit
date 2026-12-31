"""Two independent cuts, cold replay and group-layer ownership in a real add-on."""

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
        a = row["扩口"]
        check(
            row["输入"] == digest(doc)
            and row["单撤"]
            and row["试算复位"]
            and len(row["保护"]) >= 20
            and row["同移单撤"]
            and row["静态"]["留键数"] == 2
            and a["时刻数"] == 41
            and len(a["成员"]) == 2
            and len(a["邻件"]) == 3
            and 2 < a["留键数"] < 82
            and a["自身相穿"] == a["邻件相交"] == a["组内相交"] == 0
            and all(
                v["原生峰差mm"] < 0.001
                and v["口沿倍数"][0] > 1.15
                and v["保护点数"] > 100
                and v["屈角峰度"] > 85
                for v in a["分件"].values()
            ),
            "扩口试件回读不符",
        )

    result = export_study("扩口", doc, __file__, checked)
    src = Path(result["工程"]).with_name("source-panel.blend")
    check(src.is_file() and not src.is_symlink() and sha(src) == result["冷开"]["原件sha256"], "保留原片")
    return dict(result, 原片=str(src))


def shapes(c, hs, plan):
    clock = c.scene.frame_current, c.scene.frame_subframe
    items = hs.tracks.objects(c, plan.targets)
    try:
        return digest([hs.geometry(hs.seek(c, t), items, 1000.0, True)[1] for t in plan.times])
    finally:
        c.scene.frame_set(clock[0], subframe=clock[1])


def upper(c, kit, case, hs, errors):
    origin = module(kit, "cohort_scene")
    bench = module(kit, "cohort_case")
    group = bench.build(c)
    obj = case.build(c, False)
    sc = bench.example()
    sc["组"][0]["随行"].append(obj.name)
    group[obj.name] = obj
    c.scene.frame_end = 3
    prior = origin.evaluate(c, group, sc, install=True)
    doc = case.example(False)["配方"]
    doc["组"] = doc["组"][:1]
    doc.update(时段=[[1, 3, 8]], 邻件=[])
    plan = hs.Plan(doc)
    before = shapes(c, hs, plan)
    got = hs.evaluate(c, obj, doc, install=True)
    errors.append(reject(lambda: origin.revoke(c, group["铭牌"])))
    check(got["底层同移数"] == 1 and hs.replay(c, obj)["批次"] == got["批次"], "同移叠层不符")
    group["铭牌"].modifiers[-1].show_render = False
    errors.append(reject(lambda: hs.revoke(c, obj)))
    group["铭牌"].modifiers[-1].show_render = True
    check(
        hs.revoke(c, obj)["保留同移"] == 1
        and shapes(c, hs, plan) == before
        and origin.verify(c, obj)["批次"] == prior["批次"],
        "已装同移被改写",
    )
    origin.revoke(c, obj)


def create(c, kit, doc, model):
    import bpy

    hs = module(kit, "flare_scene")
    case = module(kit, "flare_case")
    obj = case.build(c, False)
    static = hs.evaluate(c, obj, case.example(False)["配方"], install=True)
    check(hs.replay(c, obj)["批次"] == static["批次"], "静止复读不符")
    hs.revoke(c, obj)
    errors = []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    upper(c, kit, case, hs, errors)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = case.build(c)
    src = model.with_name("source-panel.blend")
    c.scene.frame_set(4, subframe=0.25)
    check(
        not src.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(src), copy=True, compress=True),
        "保留试片失败",
    )
    spec = doc["配方"]
    plan = hs.Plan(spec)
    marker = shapes(c, hs, plan)
    items = hs.tracks.objects(c, plan.targets)
    base = hs.tracks.basis(c, items, hs.ATTR, False)
    before = inventory()

    def same():
        check(
            before == inventory()
            and c.scene.frame_current_final == 4.25
            and hs.tracks.basis(c, items, hs.ATTR, False) == base
            and shapes(c, hs, plan) == marker,
            "资源、动作、时钟或原件未恢复",
        )

    first = hs.evaluate(c, obj, spec)
    same()

    def invalid(raw, **kwargs):
        errors.append(reject(lambda: hs.evaluate(c, obj, raw, install=True, **kwargs)))
        same()

    invalid(dict(spec, 组=spec["组"][1:]))
    invalid(dict(spec, 时段=[[1, 7, 2]]))
    invalid(dict(spec, 邻件=[obj.name]))
    invalid(dict(spec, 邻件=["未知件"]))
    invalid(dict(spec, 名称="改过"), expected=first["批次"])
    invalid(dict(spec, 限移mm=0.2))
    invalid(dict(spec, 主伸缩范围=[0.98, 1.3]))
    sensor = c.scene.objects[plan.cuts[0].tip]
    sensor.delta_location.y = 0.002
    invalid(spec, expected=first["批次"])
    sensor.delta_location.y = 0.0
    shaft = c.scene.objects["中轴"]
    shaft.location.x = 0.083
    invalid(spec)
    shaft.location.x = 0.0
    c.view_layer.update()

    def interrupt(j, t):
        if j == len(plan.times) + 8:
            raise ValueError("模拟取消")

    invalid(spec, progress=interrupt)
    invalid(spec, validator=lambda *_: False)
    stats = hs.evaluate(c, obj, spec, install=True, expected=first["批次"])
    check(
        dict(first, 写入=True) == stats
        and hs.replay(c, obj)["批次"] == first["批次"]
        and shapes(c, hs, plan) != marker,
        "扩口装入不符",
    )
    c.scene["扩口实测"] = canonical(
        dict(原片=marker, 原件sha256=sha(src), 保护=errors, 静态=static, 同移单撤=True)
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "扩口副本保存失败",
    )


def cold(c, kit, doc, model):
    hs = module(kit, "flare_scene")
    ob = c.scene.objects[doc["对象"]]
    tests = json.loads(c.scene["扩口实测"])
    stats = hs.replay(c, ob)
    plan = hs.Plan(doc["配方"])
    guard = tests["保护"]
    other = c.scene.objects[plan.targets[1]]
    check(hs.verify(c, other) == stats, "另一件未登记")
    guard.append(reject(lambda: hs.evaluate(c, ob, doc["配方"], install=True)))
    sensor = c.scene.objects[plan.cuts[1].tip]
    sensor.delta_location.z = 0.001
    guard.append(reject(lambda: hs.replay(c, ob)))
    sensor.delta_location.z = 0.0
    m, graph, helper, keys = hs.tracks.hem_native.channel(other)

    def toggle(obj, attr, changed):
        old = getattr(obj, attr)
        setattr(obj, attr, changed)
        guard.append(reject(lambda: hs.revoke(c, ob)))
        setattr(obj, attr, old)

    toggle(m, "show_render", False)
    toggle(graph.nodes["加上补量"], "mute", True)
    toggle(keys.key_blocks[1], "lock_shape", True)
    toggle(keys.key_blocks[1], "mute", True)
    toggle(keys.animation_data.action.fcurves[0], "lock", True)
    toggle(other.data.shape_keys.key_blocks[2], "name", "手改")
    toggle(helper, "hide_render", False)
    toggle(helper, "use_fake_user", True)
    toggle(other["裁片引导"], "name", "改引导")
    point = keys.key_blocks[1].data[-1]
    value = point.co.copy()
    point.co.y += 0.002
    guard.append(reject(lambda: hs.revoke(c, ob)))
    point.co = value
    check(hs.replay(c, ob) == stats and c.scene.frame_current_final == 4.25, "扩口复读未恢复")
    out = hs.revoke(c, other)
    check(
        out["撤回件数"] == 2
        and out["撤回键数"] == stats["留键数"]
        and shapes(c, hs, plan) == tests["原片"]
        and c.scene.frame_current_final == 4.25,
        "冷开单撤不同",
    )
    return dict(tests, 输入=digest(doc), sha256=sha(model), 扩口=stats, 单撤=True, 试算复位=True)


if __name__ == "__main__":
    from scene_study import run_study

    run_study(create, cold)
