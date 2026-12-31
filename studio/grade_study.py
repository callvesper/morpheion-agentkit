"""Installed native materials, linked duplicates, interrupted writes and hand edits in a separate process."""

import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from interpose_study import reject
from paint_study import lights, module
from storage import atomic, canonical, digest, sha


def export(doc):
    from scene_study import export_study

    def checked(row):
        check(
            row["输入"] == digest(doc)
            and row["试算复原"]
            and row["撤回一致"]
            and row["旧材料保留"]
            and row["几何复读帧"] == 9
            and len(row["测量"]) == 5
            and len(row["拦截"]) >= 10,
            "调色复验记录不同",
        )

    result = export_study("调色", doc, __file__, checked)
    seed = Path(result["工程"]).parent / "panel.blend"
    check(not seed.is_symlink() and sha(seed) == result["冷开"]["原件sha256"], "原试片改变")
    return dict(result, 原片=str(seed))


def creation(c, kit, doc, model):
    import bpy

    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    base = module(kit, "grade_case").sample()
    brushes = mat.programs(base)
    mat.build(c, brushes)
    book = mat.timeline(c, brushes)
    key = doc["对象"]
    obj = c.scene.objects[key]
    original = gs.paint.apply(c, mat.plan(brushes))
    lights(c, len(brushes))
    origin = mat.state(c, brushes)
    seed = model.parent / "panel.blend"
    check(
        not seed.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(seed), copy=True, compress=True),
        "原试片未保存",
    )
    old = set(bpy.data.materials)
    d = doc["配方"]
    trial = gs.evaluate(c, obj, d)
    check(
        mat.timeline(c, brushes) == book
        and mat.state(c, brushes) == origin
        and set(bpy.data.materials) == old,
        "调色试算残留",
    )
    errors = []

    def blocked(**kw):
        errors.append(reject(lambda: gs.evaluate(c, obj, kw.pop("spec", d), install=True, **kw)))

    blocked(expected="失效")
    clock = c.scene.frame_current, c.scene.frame_subframe

    def reject_frame(ctx, _root, _report):
        ctx.scene.frame_set(4, subframe=0.375)
        return False

    blocked(validator=reject_frame)
    check((c.scene.frame_current, c.scene.frame_subframe) == clock, "调色联查后时钟未还原")
    blocked(spec=dict(d, 调整=[dict(材质=["未知"], 修改={})]))
    spec = deepcopy(d)
    spec["调整"][0]["修改"]["UV"] = "新纹理"
    blocked(spec=spec)
    spec = deepcopy(d)
    spec["调整"][0]["修改"]["明度"] = -12.0
    blocked(spec=spec)
    build = gs.build

    def interrupt(key, *args):
        if key == "金属":
            raise ValueError("模拟构建中断")
        return build(key, *args)

    with patch.object(gs, "build", interrupt):
        blocked()
    check(set(bpy.data.materials) == old and mat.state(c, brushes) == origin, "构建失败后未恢复")
    actual = gs.evaluate(c, obj, d, install=True, expected=trial["批次"])
    check(
        actual == dict(trial, 写入=True)
        and trial["原批次"] == original["批次"]
        and mat.state(c, brushes) != origin
        and mat.timeline(c, brushes) == book
        and set(bpy.data.materials) > old,
        "调色写后异常",
    )
    c.scene["调色留样"] = canonical(
        dict(
            原件sha256=sha(seed),
            原层=origin,
            原时钟=book,
            测量=actual,
            拦截=errors,
            原材料=sorted(m.name for m in old),
        )
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "调色副本未保存",
    )


def cold(c, kit, doc, model):
    import bpy

    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    brushes = mat.programs(module(kit, "grade_case").sample())
    row = json.loads(c.scene["调色留样"])
    ob = c.scene.objects[doc["对象"]]
    root, pack, old, new = gs.existing(c, ob)
    measured = pack["测量"]
    check(
        dict(measured, 写入=True) == row["测量"] and mat.timeline(c, brushes) == row["原时钟"],
        "调色冷开不同",
    )
    errors = row["拦截"]
    errors.append(reject(lambda: gs.paint.revoke(c, ob)))
    errors.append(reject(lambda: gs.evaluate(c, ob, doc["配方"], install=True)))

    def blocked():
        errors.append(reject(lambda: gs.revoke(c, ob)))

    for m in (old["发丝"], new["发丝"]):
        name = m.name
        m.name += "手改"
        blocked()
        m.name = name
        node = next(n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeEmission")
        node.mute = True
        blocked()
        node.mute = False
        root["外用"] = m
        blocked()
        del root["外用"]
    node = next(n for n in new["发丝"].node_tree.nodes if n.bl_idname == "ShaderNodeTangent")
    node.direction_type = "RADIAL"
    blocked()
    node.direction_type = "UV_MAP"
    check(gs.verify(c, ob) == measured, "用户复原后仍无法验证")
    result = gs.revoke(c, c.scene.objects["珠玉"])
    check(
        result["恢复材质"] == 5
        and mat.timeline(c, brushes) == row["原时钟"]
        and mat.state(c, brushes) == row["原层"]
        and sorted(bpy.data.materials.keys()) == row["原材料"]
        and set(old.values()) <= set(bpy.data.materials)
        and not gs.names(root)
        and gs.ATTR not in root,
        "单撤未恢复原层与原材料",
    )
    gs.paint.revoke(c, ob)
    return dict(
        sha256=sha(model),
        输入=digest(doc),
        测量=measured["分项"],
        原件sha256=row["原件sha256"],
        几何复读帧=9,
        批次=dict(改色=measured["修订批次"], 原色=measured["原批次"]),
        拦截=errors,
        试算复原=True,
        撤回一致=True,
        旧材料保留=True,
    )


def draw(c, kit, doc, src, target, sequence=("改色", "原色"), expected=None):
    import bpy

    gs = module(kit, "grade_scene")
    ob = c.scene.objects[doc["对象"]]
    stats = gs.verify(c, ob)
    sc = c.scene
    check(
        sc.render.engine == "BLENDER_EEVEE_NEXT" and target.is_dir() and not target.is_symlink(),
        "需要新建的 EEVEE 试片输出目录",
    )
    for i, name in enumerate(sequence):
        if i:
            gs.revoke(c, ob)
        code = gs.paint.stamp(gs.paint.verify(c, ob))
        check(
            code
            == (
                expected[name]
                if expected is not None
                else stats["修订批次" if name == "改色" else "原批次"]
            ),
            "材质批次不符",
        )
        path = target / (name + ".png")
        check(
            not path.exists() and not path.is_symlink() and not path.with_suffix(".json").exists(),
            "请使用新文件名",
        )
        sc.render.filepath = str(path)
        check(
            "FINISHED" in bpy.ops.render.render(write_still=True) and path.is_file(), "EEVEE 试片出图失败"
        )
        atomic(
            path.with_suffix(".json"),
            dict(
                pixel_provenance="FITTED",
                sha256=sha(path),
                试件=sha(src),
                批次=code,
                条件=name,
                引擎=sc.render.engine,
                画幅=[sc.render.resolution_x, sc.render.resolution_y],
            ),
        )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(creation, cold, draw=draw)
