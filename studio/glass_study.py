"""Verify transmission on native surfaces against two calibrated backgrounds."""

import sys
from copy import deepcopy
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from interpose_study import reject
from paint_study import lights, module
from storage import atomic, canonical, digest, sha


def export(doc):
    from scene_study import export_study

    def verify(row):
        check(
            row["输入"] == digest(doc)
            and row["实测"]["改动槽数"] == 2
            and row["实测"]["保护材质数"] == 1
            and row["试算复原"]
            and row["撤回"]
            and row["几何帧数"] == 9
            and row["玻璃节点"]
            and row["透散节点"]
            and row["原材质保留"]
            and len(row["拦截"]) >= 10,
            "透光复验不同",
        )

    out = export_study("透光", doc, __file__, verify)
    path = Path(out["工程"]).parent / "panel.blend"
    check(not path.is_symlink() and sha(path) == out["冷开"]["原件sha256"], "透光留样改变")
    return dict(out, 原片=str(path))


def creation(c, kit, doc, model):
    import bpy

    case = module(kit, "glass_case")
    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    brushes = case.brushes()
    ob = mat.build(c, brushes)
    lights(c, 3)
    c.scene.eevee.taa_render_samples = 16
    case.card(c)
    gs.paint.apply(c, mat.plan(brushes))
    obj = c.scene.objects[doc["对象"]]
    spec = doc["配方"]
    old = gs.paint.verify(c, ob)
    before = mat.state(c, brushes)
    geometry = mat.timeline(c, brushes)
    source = model.parent / "panel.blend"
    check(
        not source.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(source), copy=True, compress=True),
        "未保存参考工程",
    )
    members = set(bpy.data.materials)
    trial = gs.evaluate(c, obj, spec)
    check(
        set(bpy.data.materials) == members
        and before == mat.state(c, brushes)
        and gs.paint.verify(c, ob) == old,
        "试算未复原",
    )
    errors = []

    def block(d=spec, **kw):
        errors.append(reject(lambda: gs.evaluate(c, obj, d, install=True, **kw)))
        check(
            set(bpy.data.materials) == members
            and before == mat.state(c, brushes)
            and gs.paint.verify(c, ob) == old,
            "失败后未复原",
        )

    block(expected="过期")
    block(validator=lambda *_: False)
    for key, v in (("折射率", 0.5), ("玻璃量", 3), ("类型", "纱"), ("粗糙", 0), ("加密", [0.7, 0.42, 0.6])):
        d = deepcopy(spec)
        d["调整"][0]["修改"]["透光"][key] = v
        block(d)
    addition = gs.evaluate(c, obj, spec, expected=trial["批次"], install=True)
    pack = gs.paint.verify(c, ob)
    check(
        addition == dict(trial, 写入=True)
        and len(set(bpy.data.materials) - members) == 2
        and pack["材质"]["金属"] == old["材质"]["金属"]
        and mat.timeline(c, brushes) == geometry,
        "装入后形体或保护材质变化",
    )
    root, _, _, new = gs.existing(c, ob)
    check(
        len(gs.names(root)) == 2
        and all(
            m.surface_render_method == "BLENDED" and not m.use_transparency_overlap for m in new.values()
        ),
        "透明合成不同",
    )
    c.scene["透光留样"] = canonical(
        dict(
            原件sha256=sha(source),
            旧件=before,
            装入=mat.state(c, brushes),
            动作=geometry,
            实测=trial,
            拦截=errors,
            原材料=sorted(m.name for m in members),
        )
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "未保存透光工程",
    )


def cold(c, kit, doc, model):
    import bpy

    case = module(kit, "glass_case")
    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    record = json.loads(c.scene["透光留样"])
    first = c.scene.objects["金属"]
    cloth = c.scene.objects["褶布"]
    root, data, old, new = gs.existing(c, cloth)
    info = gs.verify(c, first)
    check(
        dict(info, 写入=False) == record["实测"]
        and record["装入"] == mat.state(c, case.brushes())
        and mat.timeline(c, case.brushes()) == record["动作"]
        and set(old) == set(new) == {"弯片", "褶布"},
        "冷开颜色与材质不符",
    )
    errors = record["拦截"]

    def flip(holder, key, value):
        backup = getattr(holder, key)
        try:
            setattr(holder, key, value)
            errors.append(reject(lambda: gs.revoke(c, first)))
        finally:
            setattr(holder, key, backup)
        check(gs.verify(c, cloth) == info, "保护测试后未恢复")

    for name, kind in [("弯片", "ShaderNodeBsdfGlass"), ("褶布", "ShaderNodeBsdfTranslucent")]:
        obj = new[name]
        tree = obj.node_tree
        check(sum(n.bl_idname == "ShaderNodeBsdfTransparent" for n in tree.nodes) == 1, "透明背景混合丢失")
        node = next(n for n in tree.nodes if n.bl_idname == kind)
        flip(node, "mute", True)
        flip(obj, "use_transparency_overlap", True)
        if name == "弯片":
            flip(tree.nodes["薄片折射率"].outputs[0], "default_value", 1.91)
            flip(node, "distribution", "GGX" if node.distribution != "GGX" else "MULTI_GGX")
        else:
            flip(cloth.data, "use_auto_texspace", False)
    # A regrade can tune a single property without replacing the rest of the optical settings.
    stamp2 = gs.evaluate(
        c,
        first,
        dict(
            名称="二次透光",
            接续=info["批次"],
            调整=[
                dict(材质=["弯片"], 修改=dict(透光=dict(粗糙=0.55, 合成="叠显"))),
                dict(材质=["褶布"], 修改=dict(透光=dict(合成="抖动"))),
            ],
        ),
        install=True,
    )
    glass = c.scene.objects["弯片"].active_material
    check(
        stamp2["改动槽数"] == 2
        and glass.use_transparency_overlap
        and glass.surface_render_method == "BLENDED"
        and cloth.active_material.surface_render_method == "DITHERED",
        "接续透光模式变化",
    )
    gs.revoke(c, first)
    check(gs.verify(c, cloth) == info, "接续撤回不符")
    restore = gs.revoke(c, cloth)
    check(
        restore["恢复材质"] == 2
        and sorted(bpy.data.materials.keys()) == record["原材料"]
        and mat.timeline(c, case.brushes()) == record["动作"]
        and mat.state(c, case.brushes()) == record["旧件"]
        and not gs.names(root)
        and gs.ATTR not in root,
        "原材质未恢复",
    )
    return dict(
        sha256=sha(model),
        输入=digest(doc),
        实测=info,
        试算复原=True,
        撤回=True,
        几何帧数=9,
        玻璃节点=True,
        透散节点=True,
        原材质保留=True,
        原件sha256=record["原件sha256"],
        拦截=errors,
        批次=dict(改后=info["修订批次"], 原片=info["原批次"]),
    )


def readings(file):
    import bpy

    image = bpy.data.images.load(str(file), check_existing=False)
    try:
        check(
            list(image.size) == [832, 320] and not image.is_float and image.channels == 4,
            "实拍校准尺寸不同",
        )
        p = np.empty(320 * 832 * 4, dtype="f")
        image.pixels.foreach_get(p)
        raw = p.reshape(320, 832, 4)[::-1, :, :3].astype(float)
        check(np.isfinite(raw).all() and raw.min() >= 0 and raw.max() <= 1.00001, "明暗底读取超界")
        linear = np.where(raw <= 0.04045, raw / 12.92, ((raw + 0.055) / 1.055) ** 2.4)
        y = linear @ np.array([0.2126, 0.7152, 0.0722])
        return {
            k: float(np.mean(y[j - 12 : j + 12, i - 20 : i + 20]))
            for k, i, j in [
                ("无遮", 401, 30),
                ("金属", 160, 135),
                ("加密", 416, 102),
                ("纱", 416, 192),
                ("玻璃", 670, 135),
            ]
        }
    finally:
        bpy.data.images.remove(image)


def contrast(samples):
    out = {}
    for key in ("改后", "原片"):
        black, white = [samples[key + k]["线性亮度"] for k in ("暗", "亮")]
        span = white["无遮"] - black["无遮"]
        check(span > 0.44, "底板亮度差不足")
        values = out[key] = {k: (white[k] - black[k]) / span for k in black if k != "无遮"}
        check(abs(values["金属"]) < 0.03, "未动的金属透出底板")
    check(max(abs(x) for x in out["原片"].values()) < 0.035, "原底读数不符")
    live = out["改后"]
    check(
        0.18 < live["玻璃"] < 0.88
        and 0.21 < live["纱"] < 0.94
        and abs(live["加密"]) < 0.17
        and live["纱"] - live["加密"] > 0.26,
        "需检查薄玻璃、纱或加密的实际成图 " + str(live),
    )
    return out


def draw(c, kit, model, dest):
    import bpy

    gs = module(kit, "grade_scene")
    case = module(kit, "glass_case")
    mat = module(kit, "paint_case")
    ob = c.scene.objects["弯片"]
    key = sha(model)
    orig = json.loads(c.scene["透光留样"])
    check(
        c.scene.render.engine == "BLENDER_EEVEE_NEXT"
        and dest.is_dir()
        and not dest.is_symlink()
        and not list(dest.iterdir()),
        "请提供空白校准输出目录",
    )
    pot = bpy.data.materials["可变灰底"].node_tree.nodes["校准"].inputs["Strength"]
    original = pot.default_value
    imgs = {}
    try:
        for group in ("改后", "原片"):
            batch = digest(gs.paint.verify(c, ob))
            for tag, level in [("暗", 0.025), ("亮", 0.67)]:
                pot.default_value = level
                c.view_layer.update()
                name = group + tag
                file = dest / (name + ".png")
                c.scene.render.filepath = str(file)
                check(
                    "FINISHED" in bpy.ops.render.render(write_still=True) and file.is_file(),
                    "未拍完明暗对照",
                )
                rec = dict(
                    pixel_provenance="FITTED",
                    sha256=sha(file),
                    试片=key,
                    批次=batch,
                    阶段=group,
                    底板强度=level,
                    引擎=c.scene.render.engine,
                    线性亮度=readings(file),
                )
                atomic(file.with_suffix(".json"), rec)
                imgs[name] = rec
            if group == "改后":
                gs.revoke(c, ob)
        check(
            sha(model) == key and mat.state(c, case.brushes()) == orig["旧件"], "实拍时试片或保护网格变化"
        )
        atomic(
            dest / "plate.json",
            dict(pixel_provenance="FITTED", 试片=key, 相对亮差=contrast(imgs), 实拍=imgs),
        )
    finally:
        pot.default_value = original


def main():
    import bpy

    from plugin_test import installed

    file, mode, key = sys.argv[sys.argv.index("--") + 1 :]
    path = Path(file)
    model = path.with_suffix(".blend")
    doc = json.loads(path.read_bytes())
    check(bpy.app.background and mode in ("构建", "复开", "出图"), "请用透光复验")
    if mode == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    else:
        check(model.samefile(bpy.data.filepath), "请使用指定试件")
    with installed() as kit:
        if mode == "出图":
            draw(bpy.context, kit, model, Path(key))
        elif mode == "构建":
            creation(bpy.context, kit, doc, model)
        else:
            atomic(path.parent / "readback.json", dict(cold(bpy.context, kit, doc, model), 标识=key))


if __name__ == "__main__":
    main()
