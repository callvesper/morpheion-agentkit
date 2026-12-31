"""Check a two-panel stack and revoke each in isolation after reopening."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from interpose_study import edit_guard, export_panel, panel_reset, reject, snapshot
from paint_study import module
from storage import canonical, digest, sha


def export(doc):
    def checked(row):
        r = row["叠片"]
        check(
            row["输入"] == digest(doc)
            and row["试算复原"]
            and row["原景复原"]
            and row["单撤"]
            and len(row["拦截"]) >= 16
            and r["时刻"] == 35
            and r["点数"] == 546
            and r["起边点距mm"][1] < 3.0
            and r["下垂"]["峰移mm"] > 4.0
            and r["随面峰差mm"] <= 0.001
            and row["双层"]
            and row["上片"]["时刻"] == 33
            and row["上片"]["邻件"] == [r["目标"]],
            "叠片原生核对不同",
        )

    return export_panel("叠片", doc, __file__, checked)


def create(c, kit, doc, model):
    import bpy

    scene = module(kit, "drape_scene")
    case = module(kit, "drape_case")
    stage = module(kit, "photo_scene")
    source = case.install(c)
    home = stage.verify(c)
    src = model.with_name("source-panel.blend")
    check(
        not src.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(src), copy=True, compress=True),
        "原片保存失败",
    )
    spec = doc["配方"]
    base = snapshot()
    errors = []

    test = scene.evaluate(c, source, spec)
    panel_reset(c, source, stage, home, base)

    def fail(s, **options):
        errors.append(reject(lambda: scene.evaluate(c, source, s, install=True, **options)))
        panel_reset(c, source, stage, home, base)

    fail(dict(spec, 脊线=[0, 1, 2]))
    fail(dict(spec, 起边限距mm=0.2))
    fail(dict(spec, 随向点=[0, 9000]))
    fail(dict(spec, 主伸缩范围=[0.99, 1.02]))
    fail(dict(spec, 邻件=[source.name]))
    fail(dict(spec, 邻件=["不存在"]))
    fail(dict(spec, 跨距=1.8), expected=test["批次"])
    fail(spec, expected="X")
    fail(spec, validator=lambda *_: False)

    def stop(i, t):
        if i == 4:
            raise ValueError("取样中断")

    fail(spec, progress=stop)
    info = scene.evaluate(c, source, spec, install=True, expected=test["批次"])
    check(dict(test, 写入=True) == info, "试算和写入不同")
    added = c.scene.objects[info["目标"]]
    new = stage.verify(c)
    errors.append(reject(lambda: scene.evaluate(c, source, spec, install=True)))
    errors.append(reject(lambda: stage.revoke(c)))
    overlap = reject(
        lambda: scene.evaluate(
            c,
            source,
            dict(spec, 名称="交叠", 邻件=[added.name]),
            install=True,
        )
    )
    check("相交" in overlap and added.name in overlap, "重叠未按邻件拦截")
    errors.append(overlap)
    cover = scene.evaluate(c, source, case.upper()["配方"], install=True)
    stage.switch(c, 1, 1)
    film = c.scene.objects[cover["目标"]]
    check(
        scene.replay(c, film)["批次"] == cover["批次"] and scene.replay(c, added)["批次"] == test["批次"],
        "双层或机位切换不同",
    )
    scene.revoke(c, film)
    stage.switch(c, *home["当前"])
    check(stage.verify(c) == new, "单撤外纱不符")
    c.scene["叠片试验"] = canonical(
        dict(原件sha256=sha(src), 拦截=errors, 原场=home, 原表=base, 双层=True, 上片=cover)
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "叠片副本保存失败",
    )


def cold(c, kit, doc, model):
    scene = module(kit, "drape_scene")
    stage = module(kit, "photo_scene")
    old = json.loads(c.scene["叠片试验"])
    o = c.scene.objects[scene.Plan(doc["配方"]).object]
    check(c.scene.frame_current_final == 3.25, "复开时钟不符")
    rec = scene.replay(c, o)
    src = c.scene.objects[doc["对象"]]

    change = edit_guard(c, scene, o, old["拦截"])
    change(o.modifiers[0], "show_render", False)
    change(o.modifiers[0].node_group.nodes["前后差"], "mute", True)
    change(o.modifiers[0].node_group.nodes["截面位置"], "operation", "SUBTRACT")
    change(o.modifiers[0].node_group.nodes["指定承载"], "transform_space", "ORIGINAL")
    change(o, "hide_render", True)
    change(o.modifiers[0].node_group.nodes["渐放"], "interpolation_type", "LINEAR")
    key = "脊始"
    # Mesh attributes can move to a different data buffer across dependency updates.
    original = o.data.attributes[key].data[0].value
    o.data.attributes[key].data[0].value = 12345
    o.data.update()
    c.view_layer.update()
    old["拦截"].append(reject(lambda: scene.revoke(c, o)))
    o.data.attributes[key].data[0].value = original
    o.data.update()
    c.view_layer.update()
    scene.verify(c, o)
    change(o.data.materials[0], "use_fake_user", True)
    change(o.data.materials[0], "roughness", 0.22)
    change(o, "name", "外部改名")
    change(o.users_collection[0], "hide_render", True)
    mark = src.data.shape_keys.key_blocks[4].data[12]
    saved = mark.co.copy()
    mark.co.y += 0.004
    old["拦截"].append(reject(lambda: scene.replay(c, o)))
    mark.co = saved
    check(scene.replay(c, o) == rec, "保护试验后复读变化")
    scene.revoke(c, o)
    check(
        stage.verify(c) == old["原场"]
        and snapshot() == old["原表"]
        and c.scene.frame_current_final == 3.25,
        "移出后未恢复摄影原场",
    )
    stage.revoke(c)
    return dict(old, 输入=digest(doc), sha256=sha(model), 叠片=rec, 原景复原=True, 单撤=True, 试算复原=True)


if __name__ == "__main__":
    from scene_study import run_study

    run_study(create, cold)
