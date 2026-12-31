"""Exercise pressure, accessory rejection and material protection above an existing hem."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from interpose_study import export_panel, inventory, reject, shapes
from paint_study import module
from storage import canonical, digest, sha


def export(doc):
    def checked(row):
        a = row["适衣"]
        check(
            row["输入"] == digest(doc)
            and row["单撤"]
            and row["试算复位"]
            and len(row["保护"]) >= 10
            and a["采样时刻数"] == 37
            and a["保护点数"] == 290
            and a["原点距不足时刻数"] > 0
            and a["原最小点距mm"] < 0
            and a["采后最小点距mm"] >= 0.65
            and a["承载原相交时刻数"] > 0
            and not a["承载相交"]
            and a["保留改摆"]
            and a["邻件相交"] == a["自身相穿"] == 0
            and a["读回峰差mm"] < 0.001
            and row["静态"]["留键数"] == 1
            and not row["静态"]["保留改摆"]
            and row["原改摆复测"],
            "适衣独立核对不符",
        )

    return export_panel("适衣", doc, __file__, checked)


def create(c, kit, doc, model):
    import bpy

    hs = module(kit, "allowance_scene")
    case = module(kit, "allowance_case")
    origin = module(kit, "hem_scene")
    simple, _, _ = case.build(c, False, False)
    static = hs.evaluate(c, simple, case.example(False)["配方"], install=True)
    check(
        hs.replay(c, simple) == dict((k, v) for k, v in static.items() if k != "写入"), "静态适衣复读不同"
    )
    hs.revoke(c, simple)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob, back, near = case.build(c)
    first = origin.replay(c, ob)
    src = model.with_name("source-panel.blend")
    c.scene.frame_set(4, subframe=0.25)
    check(
        not src.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(src), copy=True, compress=True),
        "未能保留原片",
    )
    before = inventory()
    spec = doc["配方"]
    plan = hs.Plan(spec)
    base = hs.original(c, ob, False)
    snapshot = shapes(c, origin, ob, plan.times)
    errors = []

    def same():
        check(
            inventory() == before
            and hs.original(c, ob, False) == base
            and c.scene.frame_current_final == 4.25
            and shapes(c, origin, ob, plan.times) == snapshot,
            "原几何、时间或增量对象未恢复",
        )

    test = hs.evaluate(c, ob, spec)
    same()

    def invalid(s, **kwargs):
        errors.append(reject(lambda: hs.evaluate(c, ob, s, install=True, **kwargs)))
        same()

    invalid(dict(spec, 保护行=1))
    invalid(dict(spec, 保护行=16))
    invalid(dict(spec, 承载=ob.name))
    invalid(dict(spec, 邻件=[spec["承载"]]))
    invalid(dict(spec, 承载="没有的网格"))
    invalid(dict(spec, 最多推移=1))
    # Deliberately put another object across the active panel.
    p = near.location.copy()
    near.location = (0.001, 0.0, 0.0)
    c.view_layer.update()
    invalid(spec)
    near.location = p
    c.view_layer.update()
    # A support edit between preview and Apply invalidates the calculation.
    back.delta_location.x = 0.002
    invalid(spec, expected=test["批次"])
    back.delta_location.x = 0.0
    c.view_layer.update()
    invalid(dict(spec, 限移mm=0.001))
    invalid(dict(spec, 主伸缩范围=[0.97, 1.03]))
    invalid(dict(spec, 名称="变更后"), expected=test["批次"])
    invalid(spec, expected="无效")

    def stop(ctx, o, plan):
        ctx.scene.frame_set(2, subframe=0.875)
        return False

    invalid(spec, validator=stop)

    def interrupt(i, t):
        if i == len(plan.times) + 3:
            raise ValueError("读回过程取消")

    invalid(spec, progress=interrupt)
    actual = hs.evaluate(c, ob, spec, install=True, expected=test["批次"])
    check(
        dict(test, 写入=True) == actual
        and hs.replay(c, ob)["批次"] == actual["批次"]
        and c.scene.frame_current_final == 4.25
        and shapes(c, origin, ob, plan.times) != snapshot,
        "写后核对失败",
    )
    c.scene["适衣实测"] = canonical(
        dict(原片=snapshot, 原件sha256=sha(src), 保护=errors, 静态=static, 原改摆=first)
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "适衣副本保存失败",
    )


def cold(c, kit, doc, model):
    hs = module(kit, "allowance_scene")
    origin = module(kit, "hem_scene")
    ob = c.scene.objects[doc["对象"]]
    tests = json.loads(c.scene["适衣实测"])
    stats = hs.replay(c, ob)
    guard = tests["保护"]
    guard.append(reject(lambda: origin.revoke(c, ob)))
    back = c.scene.objects[doc["配方"]["承载"]]
    back.delta_location.y = 0.0015
    guard.append(reject(lambda: hs.replay(c, ob)))
    back.delta_location.y = 0.0
    c.view_layer.update()
    guard.append(reject(lambda: hs.evaluate(c, ob, doc["配方"], install=True)))
    m, graph, helper, keys = hs.hem.channel(ob)

    def toggle(obj, attr, changed):
        old = getattr(obj, attr)
        setattr(obj, attr, changed)
        guard.append(reject(lambda: hs.revoke(c, ob)))
        setattr(obj, attr, old)

    toggle(m, "show_render", False)
    toggle(ob.modifiers[0], "show_render", False)
    toggle(graph.nodes["加上补量"], "mute", True)
    toggle(keys.key_blocks[1], "lock_shape", True)
    toggle(keys.key_blocks[1], "mute", True)
    toggle(keys.animation_data.action.fcurves[0], "lock", True)
    toggle(ob.data.shape_keys.key_blocks[2], "name", "手改")
    toggle(helper, "hide_render", False)
    toggle(helper, "use_fake_user", True)
    point = keys.key_blocks[1].data[-1]
    value = point.co.copy()
    point.co.y += 0.002
    guard.append(reject(lambda: hs.revoke(c, ob)))
    point.co = value
    check(hs.replay(c, ob) == stats and c.scene.frame_current_final == 4.25, "复读未恢复")
    result = hs.revoke(c, ob)
    plan = hs.Plan(doc["配方"])
    check(
        result["批次"] == stats["批次"]
        and result["撤回键数"] == stats["留键数"]
        and len(ob.modifiers) == 1
        and origin.replay(c, ob) == tests["原改摆"]
        and shapes(c, origin, ob, plan.times) == tests["原片"]
        and c.scene.frame_current_final == 4.25,
        "冷开单撤未回到原片",
    )
    return dict(
        tests, 输入=digest(doc), sha256=sha(model), 适衣=stats, 原改摆复测=True, 单撤=True, 试算复位=True
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(create, cold)
