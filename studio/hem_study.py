"""Reload the installed plugin on an animated panel, a static sample and a cover with an infill stack."""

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
        a = row["改摆"]
        check(
            row["输入"] == digest(doc)
            and row["单撤"]
            and row["试算复位"]
            and len(row["保护"]) >= 10
            and a["时刻"] == 33
            and a["保护点数"] == 464
            and a["读回峰差mm"] < 0.001
            and 0 < a["留键误差mm"] <= 0.047
            and a["自身相穿"] == 0
            and row["静态"]["留键数"] == 1
            and row["原补样"]["保留补样"]
            and row["原补样"]["时刻"] == 17
            and row["原补样"]["装配抽查"] == 33,
            "改摆独立核对不符",
        )

    return export_panel("改摆", doc, __file__, checked)


def extra(c, kit):
    import bpy

    hs = module(kit, "hem_scene")
    case = module(kit, "hem_case")
    layer = module(kit, "interpose_scene")
    arm = module(kit, "interpose_case")
    static = case.scene(c, False)
    report = hs.evaluate(c, static, case.example(False)["配方"], install=True)
    check(
        hs.replay(c, static)["批次"] == report["批次"] and hs.revoke(c, static)["撤回键数"] == 1,
        "静态改摆失效",
    )
    bpy.ops.wm.read_factory_settings(use_empty=True)
    nodes = arm.build(c)
    cover = nodes["盖布"]
    layer.evaluate(c, nodes, arm.example(), install=True)
    prev = layer.verify(c, cover)
    body = dict(
        名称="嵌套盖布",
        裁片="盖布",
        保护行=4,
        时段=[1, 3, 8],
        纵向站=[[0, 1, 0, 0, 0], [1, 1.01, 0, -0.18, 0.36]],
        主伸缩范围=[0.72, 1.26],
        限移mm=1.0,
    )
    data = hs.evaluate(c, cover, body, install=True)
    check(
        data["保留补样"] and len(cover.modifiers) == 2 and hs.replay(c, cover)["批次"] == data["批次"],
        "同时装入失败",
    )
    blocked = reject(lambda: layer.revoke(c, cover))
    mode = cover.modifiers[0]
    mode.show_render = False
    edited = reject(lambda: hs.revoke(c, cover))
    mode.show_render = True
    after = arm.collision(c, nodes)["统计"]
    check(after["通过"] and after["时刻数"] == 33, "改摆后校验发现接触")
    info = hs.revoke(c, cover)
    check(
        info["保留补样"] and layer.verify(c, cover) == prev and len(cover.modifiers) == 1, "单撤丢失原补样"
    )
    layer.revoke(c, cover)
    check(not cover.modifiers and arm.collision(c, nodes)["统计"]["异常时刻数"] == 16, "原始碰撞反例失效")
    return report, dict(
        info, 时刻=data["时刻"], 装配抽查=after["时刻数"], 跨层拦截=blocked, 手改拦截=edited
    )


def create(c, kit, doc, model):
    import bpy

    hs = module(kit, "hem_scene")
    case = module(kit, "hem_case")
    static, dual = extra(c, kit)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob = case.scene(c)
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
    base = hs.native.reference(c, ob, False)
    snapshot = shapes(c, hs, ob, plan.times)
    errors = []

    def same():
        check(
            inventory() == before
            and hs.native.reference(c, ob, False) == base
            and c.scene.frame_current_final == 4.25
            and shapes(c, hs, ob, plan.times) == snapshot,
            "原几何、时间或增量对象未恢复",
        )

    test = hs.evaluate(c, ob, spec)
    same()

    def invalid(s, **kwargs):
        errors.append(reject(lambda: hs.evaluate(c, ob, s, install=True, **kwargs)))
        same()

    invalid(dict(spec, 保护行=1))
    invalid(dict(spec, 限移mm=0.001))
    invalid(dict(spec, 主伸缩范围=[0.97, 1.03]))
    invalid(dict(spec, 名称="变更后"), expected=test["批次"])
    invalid(spec, expected="无效")

    def stop(ctx, o, plan):
        ctx.scene.frame_set(2, subframe=0.875)
        return False

    invalid(spec, validator=stop)

    def interrupt(i, t):
        if i == 3:
            raise ValueError("读回过程取消")

    invalid(spec, progress=interrupt)
    actual = hs.evaluate(c, ob, spec, install=True, expected=test["批次"])
    check(
        dict(test, 写入=True) == actual
        and hs.replay(c, ob)["批次"] == actual["批次"]
        and c.scene.frame_current_final == 4.25
        and shapes(c, hs, ob, plan.times) != snapshot,
        "写后核对失败",
    )
    c.scene["改摆实测"] = canonical(
        dict(原片=snapshot, 原件sha256=sha(src), 保护=errors, 静态=static, 原补样=dual)
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "改摆副本保存失败",
    )


def cold(c, kit, doc, model):
    hs = module(kit, "hem_scene")
    ob = c.scene.objects[doc["对象"]]
    tests = json.loads(c.scene["改摆实测"])
    stats = hs.replay(c, ob)
    guard = tests["保护"]
    guard.append(reject(lambda: hs.evaluate(c, ob, doc["配方"], install=True)))
    m, graph, helper, keys = hs.native.channel(ob)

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
        and not ob.modifiers
        and shapes(c, hs, ob, plan.times) == tests["原片"]
        and c.scene.frame_current_final == 4.25,
        "冷开单撤未回到原片",
    )
    return dict(tests, 输入=digest(doc), sha256=sha(model), 改摆=stats, 单撤=True, 试算复位=True)


if __name__ == "__main__":
    from scene_study import run_study

    run_study(create, cold)
