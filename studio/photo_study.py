"""Cold-open a native lighting stage with animated linked geometry and real source lamps."""

import sys
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from paint_study import lights, module
from storage import atomic, canonical, digest, sha


def export(spec):
    from scene_study import export_study

    def verify(row):
        check(
            row["输入"] == digest(spec)
            and row["原场复原"]
            and row["跨场九帧"]
            and row["失败恢复"]
            and row["机灯组合"] == len(spec["机位"]) * len(spec["灯组"])
            and row["投影峰差px"] < 0.12
            and len(row["手改保护"]) >= 6
            and row["副层复原"]
            and row["画幅校准"]
            and row["空白拦截"]
            and row["共享保护"],
            "摄影复验材料变化",
        )

    return export_study("摄影", spec, __file__, verify)


def parts(kit):
    solver = module(kit, "paint_case")
    fabric = module(kit, "band_case").example()["试片"]
    swatches = solver.programs(
        dict(试片=dict(暖金=dict(样式="金属"), 垂纱=fabric["下缘褶布"], 晶片=fabric["沿轴弯片"]))
    )
    return solver, swatches, module(kit, "paint_bind"), module(kit, "photo_scene")


def old(sc):
    return digest(
        [
            sc.name,
            sc.frame_current,
            sc.camera.name,
            sc.world.name,
            sc.render.engine,
            [sc.render.resolution_x, sc.render.resolution_y],
            sc.view_settings.view_transform,
            sorted(
                (
                    o.name,
                    o.data.name,
                    list(o.location),
                    list(o.rotation_euler),
                    o.hide_render,
                    o.hide_viewport,
                    o.data.energy,
                )
                for o in sc.objects
                if o.type == "LIGHT"
            ),
            sorted(x.name for x in sc.collection.children),
        ]
    )


def creation(c, kit, spec, path):
    import bpy

    case, brushes, bind, stage = parts(kit)
    obj = case.build(c, brushes)
    ref = c.scene
    ref.name = "原始布光"
    lights(c, len(brushes))
    bind.apply(c, case.plan(brushes))
    grp = bpy.data.collections.new("共用子层")
    c.scene.collection.children.link(grp)
    for o in list(ref.objects):
        if o.type == "LIGHT" or o == obj:
            grp.objects.link(o)
            ref.collection.objects.unlink(o)
    c.view_layer.update()
    c.view_layer.objects.active = obj
    obj.select_set(True)
    initial = old(ref)
    snap = case.state(c, brushes)
    proof = case.timeline(c, brushes)
    now = time.monotonic()
    info = stage.create(c, spec)
    elapsed = time.monotonic() - now
    stage.switch(c, len(spec["机位"]) - 1, len(spec["灯组"]) - 1)
    c.scene["摄影回放"] = canonical(dict(旧场=initial, 材质=snap, 运动=proof, 分场秒=elapsed, 分场=info))
    check(
        old(ref) == initial
        and case.timeline(c, brushes) == proof
        and not any(o.type == "LIGHT" and o in list(ref.objects) for o in c.scene.objects),
        "原场景灯光或共用数据有变化",
    )
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "样例未保存",
    )


def guards(c, reel, stage):
    import bpy

    scene = c.scene
    src = bpy.data.scenes[reel["原场景"]]
    events = []

    def stop(key):
        try:
            stage.revoke(c)
        except ValueError:
            check(c.scene == scene and src.name in bpy.data.scenes, "手改时场景丢失")
            events.append(key)
        else:
            raise ValueError("未保留手工改动 " + key)

    camera = scene.camera
    lens = camera.data.fisheye_fov
    camera.data.fisheye_fov = lens * 0.85
    stop("镜头值")
    camera.data.fisheye_fov = lens
    lamp = scene.objects[reel["灯"][0]]
    power = lamp.data.energy
    lamp.data.energy = power + 1
    stop("灯光修改")
    lamp.data.energy = power
    backdrop = scene.objects[reel["幕布"]].data.materials[0]
    spot = backdrop.node_tree.nodes["星点"].outputs[0]
    strength = spot.default_value
    spot.default_value = strength + 0.19
    stop("背景手改")
    spot.default_value = strength
    width = scene.render.resolution_x
    scene.render.resolution_x += 1
    stop("画幅手改")
    scene.render.resolution_x = width
    camera.delta_location.y = 0.217
    stop("增量偏移")
    camera.delta_location.y = 0.0
    src.collection.objects.link(camera)
    stop("摄影机复用")
    src.collection.objects.unlink(camera)
    check(stage.verify(c) == reel, "恢复手工修改后设备摘要有变化")
    return events


def inventory():
    import bpy

    return [
        [k, sorted(x.name for x in getattr(bpy.data, k))]
        for k in ("scenes", "collections", "objects", "cameras", "meshes", "materials", "worlds", "lights")
    ]


def cold(c, kit, spec, path):
    import bpy

    d, brushes, bind, stage = parts(kit)
    rec = json.loads(c.scene["摄影回放"])
    reel = stage.verify(c)
    source = bpy.data.scenes[reel["原场景"]]
    check(
        len(bpy.data.scenes) == 2
        and not bpy.data.libraries
        and not bpy.data.texts
        and old(source) == rec["旧场"]
        and d.state(c, brushes) == rec["材质"]
        and d.timeline(c, brushes) == rec["运动"],
        "新进程几何、原灯或材质不符",
    )
    events = guards(c, reel, stage)
    record = []
    photo_cover = module(kit, "photo_cover")
    occlusion = []
    profiles = []
    profile = module(kit, "photo_profile")
    for i, entry in enumerate(spec["机位"]):
        for j, _ in enumerate(spec["灯组"]):
            stage.switch(c, i, j)
            c.scene.frame_set(1 + ((i + j * 2) % 9))
            item = stage.verify(c)
            r = stage._project(c.scene, spec["机位"][i])
            mat = c.scene.objects[item["幕布"]].data.materials[0]
            ratio = mat.node_tree.nodes["画幅宽高比"].outputs[0].default_value
            w, h = entry["尺寸"]
            check(abs(ratio - w / h) < 1e-6, "背景宽高比没有更新")
            check(old(source) == rec["旧场"] and item["当前"] == [i, j], "原场被改动或换灯失败")
            if spec["灯组"][j]["辉光"] > 0:
                node = next(n for n in c.scene.node_tree.nodes if n.type == "R_LAYERS")
                check(node.scene == c.scene and node.layer == c.view_layer.name, "合成输入指向错误的场景")
            if j == 0 and i < 2:
                objects = {k: [c.scene.objects[k]] for k in brushes}
                # A custom close-up lens may intentionally exclude the independent samples.
                try:
                    row = photo_cover.stage(c, objects, long_side=384)
                    profiles.append(
                        profile.stage(c, objects, "垂纱", [h * (0.5 + k * 0.046) for k in range(-3, 4)])
                    )
                    occlusion.append(row)
                except ValueError as exc:
                    if "裁切平面" not in str(exc):
                        raise
                    occlusion.append(dict(机位=entry["名称"], 缺测=str(exc)))
                    profiles.append(dict(机位=entry["名称"], 缺测=str(exc)))
            record.append(r)
    stage.revoke(c)
    check(
        c.scene == source
        and old(source) == rec["旧场"]
        and d.state(c, brushes) == rec["材质"]
        and d.timeline(c, brushes) == rec["运动"],
        "原场景未恢复",
    )
    start = inventory()
    with patch.object(stage, "_project", side_effect=ValueError("焦平面故障")):
        try:
            stage.create(c, spec)
        except ValueError as exc:
            check(str(exc) == "焦平面故障", "故障路径不符")
        else:
            raise ValueError("未拦截设备回读故障")
    check(c.scene == source and inventory() == start and old(source) == rec["旧场"], "设备回滚不完整")
    before = c.view_layer.name
    other = source.view_layers.new("副视层")
    c.window.view_layer = other
    stage.create(c, spec)
    check(c.view_layer.name == other.name, "进入摄影场景时图层变化")
    if c.scene.use_nodes:
        layer = next(n for n in c.scene.node_tree.nodes if n.type == "R_LAYERS")
        check(layer.layer == other.name, "合成输入没有读入副视层")
    stage.revoke(c)
    check(c.view_layer == other, "撤摄影未回到原图层")
    c.window.view_layer = source.view_layers[before]
    source.view_layers.remove(other)
    check(
        inventory() == start and d.timeline(c, brushes) == rec["运动"] and old(source) == rec["旧场"],
        "摄影重复装配变化",
    )
    bind.revoke(c, c.scene.objects[next(iter(brushes))])
    frame = module(kit, "photo_frame")
    sample = np.zeros((48, 72, 4), "f")
    sample[:, :, 3] = 1.0
    try:
        frame.pixels(sample)
    except ValueError as exc:
        check("单色" in str(exc), "空白拦截原因不明")
    else:
        raise ValueError("不应接受空白的渲染")
    sample[5:23, 7:37, 0] = 1.0
    frame.pixels(sample)
    return dict(
        输入=digest(spec),
        sha256=sha(path),
        分场=rec["分场"],
        分场秒=rec["分场秒"],
        投影峰差px=max(record),
        机灯组合=len(record),
        原场复原=True,
        跨场九帧=True,
        画幅校准=True,
        遮挡=occlusion,
        轮廓边=profiles,
        副层复原=True,
        手改保护=events,
        共享保护=True,
        失败恢复=True,
        空白拦截=True,
        pixel_provenance="FITTED",
    )


def draw(c, kit, spec, path):
    stage = module(kit, "photo_scene")
    capture = module(kit, "photo_frame")
    folder = path.parent / "灯光"
    folder.mkdir()
    samples = []
    key = sha(path)
    for i in range(len(spec["机位"])):
        for j in range(len(spec["灯组"])):
            result = stage.switch(c, i, j)
            name = f"camera{i + 1:02}-light{j + 1:02}.png"
            out = capture.shoot(c, folder / name, key)
            samples.append(dict(result, 文件=name, 散列=out["sha256"], 明暗=out["画面"]["亮度分位"]))
    atomic(folder / "camera.json", dict(来源=key, 样本=samples, pixel_provenance="FITTED"))


def main():
    import bpy

    from plugin_test import installed

    arg, mode, key = sys.argv[sys.argv.index("--") + 1 :]
    path = Path(arg)
    spec = json.loads(path.read_bytes())
    model = path.with_suffix(".blend")
    check(bpy.app.background and mode in ("构建", "复开", "出图"), "从座舱使用本命令")
    if mode == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    else:
        check(model.samefile(bpy.data.filepath), "未加载指定工程")
    with installed() as kit:
        if mode == "构建":
            creation(bpy.context, kit, spec, model)
        elif mode == "复开":
            atomic(path.parent / "readback.json", dict(cold(bpy.context, kit, spec, model), 标识=key))
        else:
            draw(bpy.context, kit, spec, model)


if __name__ == "__main__":
    main()
