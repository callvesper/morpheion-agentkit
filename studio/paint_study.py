"""Build and verify editable material studies in separate Blender processes."""

import importlib
import math
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from storage import atomic, canonical, digest, sha


def module(kit, k):
    return importlib.import_module(kit.__name__ + "." + k)


def export(doc):
    from scene_study import export_study

    def checked(row):
        n = len(doc["试片"])
        check(
            row["配方摘要"] == digest(doc)
            and row["安装"]["材质数"] == n
            and row["安装"]["对象数"] == n
            and row["撤回"]["恢复槽数"] == n
            and row["动作帧"] == 9
            and len(row["UV"]) == n
            and row["重复装配一致"]
            and row["共享保护"]
            and row["原件复原"]
            and row["写后恢复"]
            and row["pixel_provenance"] == "FITTED"
            and len(row["手改保留"]) >= 6,
            "材质试件复验不符",
        )

    return export_study("材质", doc, __file__, checked)


def lights(c, n):
    import bpy
    from mathutils import Vector

    sc = c.scene
    sc.render.engine = "BLENDER_EEVEE_NEXT"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.eevee.taa_render_samples = 28
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.resolution_percentage = 100
    sc.render.resolution_x = 256 * min(5, n) + 64
    sc.render.resolution_y = 256 * ((n + 4) // 5) + 64
    unit = sc.unit_settings.scale_length * 1000.0
    world = bpy.data.worlds.new("底色")
    sc.world = world
    world.use_nodes = True
    bg = next(x for x in world.node_tree.nodes if x.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.024, 0.026, 0.043, 1.0)
    for tag, d, p, t, shade in [
        ("主灯", [-0.48, -0.64, 0.60], 2.7, [1.0, 0.91, 0.84], True),
        ("柔光", [0.85, -0.7, 0.13], 1.19, [0.72, 0.77, 1.0], False),
        ("逆光", [-0.46, 0.63, 0.62], 2.7, [0.97, 0.84, 1.0], True),
    ]:
        l = bpy.data.lights.new(tag, "SUN")
        l.energy = p
        l.color = t
        l.angle = math.radians(13.0)
        l.use_shadow = shade
        ob = bpy.data.objects.new(tag, l)
        sc.collection.objects.link(ob)
        ob.location = Vector(d) * 2
        ob.rotation_euler = Vector(d).to_track_quat("Z", "Y").to_euler()
    data = bpy.data.cameras.new("样板")
    cam = bpy.data.objects.new(data.name, data)
    sc.collection.objects.link(cam)
    sc.camera = cam
    data.type = "ORTHO"
    cam.location = (0.0, -3.8, 0.0)
    cam.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
    data.ortho_scale = (min(5, n) + 0.25) * 342 / unit
    for area in c.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.region_3d.view_perspective = "CAMERA"
            space.shading.color_type = "MATERIAL"


def chart(c, specs, kit):
    m = module(kit, "uv_metric")
    name = module(kit, "paint_case").UV
    return {
        k: m.inspect(c.scene.objects[k], name, c.scene.unit_settings.scale_length * 1000.0, grid=32)
        for k in specs
    }


def first(c, kit, recipe, path):
    import bpy

    d = module(kit, "paint_case")
    bind = module(kit, "paint_bind")
    pieces = d.programs(recipe)
    root = d.build(c, pieces)
    import numpy as np

    live = module(kit, "live")
    for k in root.data.shape_keys.key_blocks:
        check(
            np.array_equal(live.array(k.points, "co", 3), live.array(k.data, "co", 3)),
            "形态键批量读取的坐标顺序不符",
        )
    lights(c, len(pieces))
    summary = chart(c, pieces, kit)
    entry = dict(原始=d.state(c, pieces), 轨迹=d.timeline(c, pieces), 纹理=digest(summary))
    start = time.monotonic()
    entry["安装"] = bind.apply(c, d.plan(pieces))
    entry["安装秒"] = time.monotonic() - start
    check(d.timeline(c, pieces) == entry["轨迹"] and chart(c, pieces, kit) == summary, "材质改变网格")
    entry["着色"] = d.state(c, pieces)
    check(entry["着色"] != entry["原始"] and root.name in pieces, "未更换对象槽")
    c.scene["材质留样"] = canonical(entry)
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "试件未保存",
    )


def changes(c, kit, root, report, first):
    import bpy

    bind = module(kit, "paint_bind")
    d = module(kit, "paint_case")
    names = []

    def reject(key):
        try:
            bind.revoke(c, root)
        except ValueError:
            check(bind.ATTR in root and root.material_slots[0].link == "OBJECT", "手改时误删原件")
            names.append(key)
            return
        raise ValueError("未保护人工编辑 " + key)

    m = root.material_slots[0].material
    if "纹路" in report["安装"] and root.name in report["安装"]["纹路"]:
        from morpheion_core.band_metric import UV

        layer = root.data.uv_layers[UV].uv[2]
        base = layer.vector[:]
        layer.vector[0] += 0.3
        reject("纹路坐标")
        check(base != layer.vector[:], "未保护毫米纹路")
        layer.vector = base
    if "细纹浓度" in m.node_tree.nodes:
        level = m.node_tree.nodes["细纹浓度"].outputs[0]
        previous = level.default_value
        level.default_value += 0.186
        reject("细纹改动")
        check(level.default_value != previous, "未保护细纹浓度")
        level.default_value = previous
    shader = m.node_tree.nodes["基色"]
    out = shader.outputs[0]
    old = out.default_value[:]
    out.default_value = (0.3, 0.2, 0.46, 1.0) if old[0] > 0.6 else (0.81, 0.2, 0.64, 1.0)
    reject("改色")
    check(old != out.default_value[:], "手改颜色丢失")
    out.default_value = old
    shader.label = "手工标签"
    reject("节点")
    shader.label = "基色"
    m.use_fake_user = True
    reject("外部使用")
    m.use_fake_user = False
    uv = root.data.uv_layers[d.UV].uv[4]
    saved = uv.vector[:]
    uv.vector[1] += 0.006
    reject("UV")
    check(saved != uv.vector[:], "手改 UV 丢失")
    uv.vector = saved
    k = first.data.shape_keys.key_blocks[1].data[12]
    old = k.co[:]
    k.co[0] += 0.01
    reject("形态")
    check(old != k.co[:], "手改形态丢失")
    k.co = old
    aux = bpy.data.materials.new("额外使用者")
    t = first.material_slots[0]
    keep = t.material
    t.material = aux
    reject("换槽")
    check(t.material == aux, "人工赋色丢失")
    t.material = keep
    bpy.data.materials.remove(aux)
    check(digest(bind.verify(c, root)) == report["安装"]["批次"], "撤回前状态不符")
    return names


def audit(c, kit, doc, path):
    import bpy

    d = module(kit, "paint_case")
    bind = module(kit, "paint_bind")
    specs = d.programs(doc)
    record = json.loads(c.scene["材质留样"])
    root = c.scene.objects[next(reversed(specs))]
    first = c.scene.objects[next(iter(specs))]
    check(
        not bpy.data.libraries
        and not bpy.data.texts
        and c.scene.frame_current == 1
        and c.scene.camera
        and c.scene.render.engine == "BLENDER_EEVEE_NEXT"
        and d.state(c, specs) == record["着色"]
        and d.timeline(c, specs) == record["轨迹"]
        and digest(bind.verify(c, root)) == record["安装"]["批次"],
        "重开丢失材质或动作",
    )
    uv = chart(c, specs, kit)
    check(digest(uv) == record["纹理"], "纹理展开改变")
    fine = {}
    for name, spec in specs.items():
        if "细纹" not in spec:
            continue
        m = c.scene.objects[name].material_slots[0].material
        nodes = m.node_tree.nodes
        settings = {k: nodes["细纹" + k].outputs[0].default_value for k in spec["细纹"]}
        check(
            all(
                abs(v - spec["细纹"][k]) < 0.00001 and nodes["细纹" + k].outputs[0].is_linked
                for k, v in settings.items()
            ),
            "细纹控制没有接通",
        )
        fine[name] = dict(参数=settings, 节点数=len(nodes))
    warnings = changes(c, kit, root, record, first)
    start = time.monotonic()
    back = bind.revoke(c, root)
    delay = time.monotonic() - start

    def initial():
        check(
            d.state(c, specs) == record["原始"]
            and d.timeline(c, specs) == record["轨迹"]
            and [m.name for m in bpy.data.materials if m.users] == [d.MASTER]
            and not any(bind.ATTR in o for o in c.scene.objects),
            "网格、共享材料或原动画未完整恢复",
        )

    initial()
    attempt = d.plan(specs)
    changed = dict(attempt, 指派=[dict(x, 原材质="另一个槽") for x in attempt["指派"]])
    for key, job in [("原槽不符", changed), ("重复槽", dict(attempt, 指派=attempt["指派"] * 2))]:
        try:
            bind.apply(c, job)
        except ValueError:
            warnings.append(key)
        else:
            raise ValueError("未保留 " + key)
        initial()
    with patch.object(bind, "verify", side_effect=ValueError("注入回读故障")):
        try:
            bind.apply(c, attempt)
        except ValueError as e:
            check(str(e) == "注入回读故障", "故障路径错误")
        else:
            raise ValueError("没有在写后回读时停止")
    initial()
    check(bind.apply(c, attempt) == record["安装"] and d.state(c, specs) == record["着色"], "复建不一致")
    check(bind.revoke(c, first) == back, "再次撤回失败")
    initial()
    return dict(
        配方摘要=digest(doc),
        sha256=sha(path),
        安装=record["安装"],
        撤回=back,
        安装秒=record["安装秒"],
        撤回秒=delay,
        UV=uv,
        细纹=fine,
        动作帧=9,
        轨迹=record["轨迹"],
        重复装配一致=True,
        共享保护=True,
        原件复原=True,
        写后恢复=True,
        手改保留=warnings,
        pixel_provenance="FITTED",
    )


def draw(c, kit, path, target):
    import bpy

    bind = module(kit, "paint_bind")
    row = json.loads(c.scene["材质留样"])
    check(digest(bind.verify(c, c.active_object)) == row["安装"]["批次"], "试片记录变化")
    check(
        not target.exists() and not target.is_symlink() and not target.with_suffix(".json").exists(),
        "请指定新输出",
    )
    s = c.scene
    s.render.filepath = str(target)
    check("FINISHED" in bpy.ops.render.render(write_still=True) and target.is_file(), "未生成样板")
    atomic(
        target.with_suffix(".json"),
        dict(
            试件=sha(path),
            pixel_provenance="FITTED",
            sha256=sha(target),
            批次=row["安装"]["批次"],
            引擎=s.render.engine,
            画幅=[s.render.resolution_x, s.render.resolution_y],
        ),
    )


def main():
    import bpy

    from plugin_test import installed

    name, mode, key = sys.argv[sys.argv.index("--") + 1 :]
    file = Path(name)
    path = file.with_suffix(".blend")
    doc = json.loads(file.read_bytes())
    check(bpy.app.background and mode in ("构建", "复开", "出图", "取色", "轮廓"), "请从座舱调用")
    if mode in ("构建", "取色", "轮廓"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
    else:
        check(path.samefile(bpy.data.filepath), "未加载指定试片")
    with installed() as kit:
        c = bpy.context
        if mode == "构建":
            first(c, kit, doc, path)
        elif mode == "出图":
            draw(c, kit, path, Path(key))
        elif mode in ("取色", "轮廓"):
            selection = module(kit, "swatch_image")
            n = len(bpy.data.images)
            if mode == "轮廓":
                out = {k: selection.trace(view) for k, view in doc.items()}
            else:
                out = selection.read(doc["图片"], doc["色站"], doc.get("sha256"), pairs=doc.get("明暗对照"))
            check(len(bpy.data.images) == n, "输入图片留在场景中")
            atomic(file.parent / "readback.json", out)
        else:
            out = audit(c, kit, doc, path)
            atomic(file.parent / "readback.json", dict(out, 标识=key))


if __name__ == "__main__":
    main()
