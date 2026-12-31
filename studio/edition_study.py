"""Stacked palette verification in a fresh Blender process, with every preexisting material kept."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from interpose_study import reject
from paint_study import lights, module
from storage import atomic, canonical, digest, sha


def export(doc):
    from scene_study import export_study

    def checked(x):
        check(
            x["输入"] == digest(doc)
            and x["撤回一致"]
            and len(x["历次几何"]) == 3
            and len(set(x["历次几何"])) == 1
            and len(x["历次几何"][0]) == 64
            and x["几何复读帧"] == 9
            and len(x["拦截"]) >= 14
            and x["连续复调"] == 8
            and len(x["层次"]) == 2
            and x["单撤后"] == x["层次"][0]["批次"],
            "复调核对变化",
        )

    result = export_study("复调", doc, __file__, checked)
    f = Path(result["工程"]).with_name("first.blend")
    check(f.is_file() and not f.is_symlink() and sha(f) == result["冷开"]["一级调色sha256"], "首调文件不同")
    return dict(result, 首调=str(f))


def setup(c, kit, doc, model):
    import bpy

    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    brushes = mat.programs(module(kit, "grade_case").sample())
    mat.build(c, brushes)
    timeline = mat.timeline(c, brushes)
    gs.paint.apply(c, mat.plan(brushes))
    lights(c, len(brushes))
    obj = c.scene.objects[doc["二次"]["对象"]]
    state = lambda: mat.state(c, brushes)
    base = state()
    names = sorted(bpy.data.materials.keys())
    first = doc["初次"]
    orig = gs.evaluate(c, c.scene.objects[first["对象"]], first["配方"], install=True)
    seed = model.with_name("first.blend")
    check(
        "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(seed), copy=True, compress=True),
        "首调没有保存",
    )
    prior = state()
    keys = set(bpy.data.materials)
    spec = dict(doc["二次"]["配方"], 接续=orig["批次"])
    guards = []

    def bad(table, **kw):
        guards.append(reject(lambda: gs.evaluate(c, obj, table, install=True, **kw)))
        check(
            prior == state()
            and set(bpy.data.materials) == keys
            and gs.verify(c, obj)["批次"] == orig["批次"],
            "失败后遗留变更",
        )

    bad(doc["二次"]["配方"])
    bad(dict(spec, 接续="0" * 64))
    bad(spec, expected="1" * 64)
    time = c.scene.frame_current, c.scene.frame_subframe

    def failure(ctx, root, report):
        ctx.scene.frame_set(4, subframe=0.75)
        return False

    bad(spec, validator=failure)
    check(time == (c.scene.frame_current, c.scene.frame_subframe), "时钟恢复失败")
    trial = gs.evaluate(c, obj, spec)
    check(
        prior == state() and set(bpy.data.materials) == keys and not trial["写入"] and trial["层数"] == 2,
        "试算残留",
    )
    actual = gs.evaluate(c, obj, spec, expected=trial["批次"], install=True)
    check(
        actual == dict(trial, 写入=True) and prior != state() and mat.timeline(c, brushes) == timeline,
        "复调改变试片几何",
    )
    levels = gs.layers(c, obj)
    c.scene["复调留样"] = canonical(
        dict(
            时钟=timeline,
            原色=base,
            首调=prior,
            复调=state(),
            层次=levels,
            原材料=names,
            拦截=guards,
            一级调色sha256=sha(seed),
            批次=dict(原色=orig["原批次"], 首调=orig["修订批次"], 复调=actual["修订批次"]),
        )
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "复调副本未保存",
    )


def cold(c, kit, doc, model):
    import bpy

    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    brushes = mat.programs(module(kit, "grade_case").sample())
    obj = c.scene.objects[doc["二次"]["对象"]]
    root, pack, old, new = gs.existing(c, obj)
    row = json.loads(c.scene["复调留样"])
    screens = []

    def compare(key):
        ts = mat.timeline(c, brushes)
        check(
            ts == row["时钟"]
            and mat.state(c, brushes) == row[key]
            and digest(gs.paint.verify(c, obj)) == row["批次"][key],
            "先前指派、网格或原材质不符 " + key,
        )
        screens.append(ts)

    compare("复调")
    levels = gs.layers(c, obj)
    check(
        levels == row["层次"] and len(levels) == 2 and levels[1]["批次"] == pack["测量"]["批次"],
        "层次未读回",
    )
    guard = row["拦截"]
    guard.append(reject(lambda: gs.paint.revoke(c, obj)))
    guard.append(
        reject(lambda: gs.evaluate(c, obj, dict(doc["二次"]["配方"], 接续=levels[0]["批次"]), install=True))
    )

    def blocked():
        guard.append(reject(lambda: gs.revoke(c, obj)))

    material = root[gs.history(root)[0]["记录"]["保留"]["虹膜"]]
    for m in [material, old["虹膜"], new["虹膜"]]:
        node = next(n for n in m.node_tree.nodes if n.type == "EMISSION")
        node.mute = True
        blocked()
        node.mute = False
        root["借用"] = m
        blocked()
        del root["借用"]
    saved = root[gs.HISTORY]
    root[gs.HISTORY] = "[]"
    blocked()
    root[gs.HISTORY] = saved
    check(gs.layers(c, obj) == levels, "手改撤销后内容有变化")
    # A third layer modifies one swatch already touched twice.
    third = dict(
        名称="亮度试笔", 接续=levels[-1]["批次"], 调整=[dict(材质=["虹膜"], 修改={})], 曝光EV=-0.08
    )
    gs.evaluate(c, obj, third, install=True)
    check(len(gs.layers(c, obj)) == 3, "三层读取不符")
    tip = gs.verify(c, obj)["批次"]
    for idx in range(4, gs.MAX_LAYERS + 1):
        tip = gs.evaluate(c, obj, dict(third, 名称="连续调色" + str(idx), 接续=tip), install=True)["批次"]
    stack = gs.layers(c, obj)
    check(len(stack) == 8 and len({r["批次"] for r in stack}) == 8, "顶层数量或批次重复")
    guard.append(reject(lambda: gs.evaluate(c, obj, dict(third, 接续=tip), install=True)))
    check(gs.layers(c, obj) == stack, "超限后损坏原层")
    for r in reversed(stack[2:]):
        check(gs.revoke(c, obj)["批次"] == r["批次"], "单步撤回顺序异常")
    check(gs.layers(c, obj) == levels and mat.state(c, brushes) == row["复调"], "三层撤回失败")
    gs.revoke(c, c.scene.objects["柔光"])
    compare("首调")
    single = gs.verify(c, obj)["批次"]
    check(gs.layers(c, obj) == levels[:1] and gs.HISTORY not in root, "单撤误改首调")
    gs.revoke(c, c.scene.objects["金属"])
    compare("原色")
    check(
        not gs.names(root)
        and gs.ATTR not in root
        and gs.HISTORY not in root
        and sorted(bpy.data.materials.keys()) == row["原材料"],
        "撤回遗留材质或引用",
    )
    gs.paint.revoke(c, obj)
    return dict(
        sha256=sha(model),
        输入=digest(doc),
        一级调色sha256=row["一级调色sha256"],
        历次几何=screens,
        几何复读帧=9,
        批次=row["批次"],
        层次=levels,
        单撤后=single,
        撤回一致=True,
        拦截=guard,
        连续复调=len(stack),
    )


def main():
    import bpy

    from plugin_test import installed

    data, mode, key = sys.argv[sys.argv.index("--") + 1 :]
    table = Path(data)
    doc = json.loads(table.read_bytes())
    model = table.with_suffix(".blend")
    check(bpy.app.background and mode in ("构建", "复开", "出图"), "使用复调复验")
    if mode == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    else:
        check(model.samefile(bpy.data.filepath), "加载工程不同")
    with installed() as kit:
        if mode == "构建":
            setup(bpy.context, kit, doc, model)
        elif mode == "复开":
            atomic(table.parent / "readback.json", dict(cold(bpy.context, kit, doc, model), 标识=key))
        else:
            from grade_study import draw

            expected = json.loads(bpy.context.scene["复调留样"])["批次"]
            draw(bpy.context, kit, doc["二次"], model, Path(key), ("复调", "首调", "原色"), expected)


if __name__ == "__main__":
    main()
